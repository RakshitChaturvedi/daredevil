"""Build, deploy and verify the Sarathi phone app. Run from voice_agent/."""
import hashlib
import json
from pathlib import Path
import secrets
import sys
import zipfile

import boto3
from botocore.exceptions import ClientError
import httpx

build = Path("build")
bundle = build / "phone.zip"
region = "ap-south-1"
stack = "sarathi-voice-phone"


def package():
    deps = build / "lambda"
    if not (deps / "_awscrt.abi3.so").exists():
        raise RuntimeError("Install Linux wheels first, see docs/phone.md")
    with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as out:
        for file in deps.rglob("*"):
            if file.is_file() and "__pycache__" not in file.parts:
                out.write(file, file.relative_to(deps))
        for file in ["cloud.py", "server.py", "brain.py", "speech.py", "navigation.py",
                     "static/index.html", "static/pcm-vad-processor.js"]:
            out.write(file)
        assert not any(Path(name).name.startswith(".env") for name in out.namelist())
        if sum(i.file_size for i in out.infolist()) > 250 * 1024**2:
            raise RuntimeError("Lambda package is too large")
    print("Built", bundle, bundle.stat().st_size, "bytes", flush=True)


def deploy():
    session = boto3.Session(region_name=region)
    account = session.client("sts").get_caller_identity()["Account"]
    cf = session.client("cloudformation")
    template = Path("phone.yaml").read_text(encoding="utf-8-sig")
    cf.validate_template(TemplateBody=template)
    config = build / f"sarathi-voice-phone-{account}.json"
    try:
        info = cf.describe_stacks(StackName=stack)["Stacks"][0]
    except ClientError as exc:
        if "does not exist" not in str(exc):
            raise
        info = None
    if info and (not config.exists() or info.get("Description") != "Sarathi private phone app"):
        raise RuntimeError("Check ownership of the existing stack before updating")
    s3 = session.client("s3")
    if not config.exists():
        settings = dict(Bucket="sarathi-voice-phone-" + secrets.token_hex(12),
                        SessionKey=secrets.token_hex(32), code=secrets.token_hex(12))
        config.write_text(json.dumps(settings))
    settings = json.loads(config.read_text())
    bucket = settings["Bucket"]
    try:
        s3.head_bucket(Bucket=bucket, ExpectedBucketOwner=account)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": region})
    key = hashlib.sha256(bundle.read_bytes()).hexdigest() + ".zip"
    s3.upload_file(str(bundle), bucket, key, ExtraArgs={"ExpectedBucketOwner": account})
    code = settings["code"]
    params = dict(Artifact=key, Bucket=bucket, AccessHash=hashlib.sha256(code.encode()).hexdigest(),
                  SessionKey=settings["SessionKey"])
    operation = "update" if info else "create"
    print("Starting stack", operation, flush=True)
    try:
        getattr(cf, operation + "_stack")(StackName=stack, TemplateBody=template,
            Capabilities=["CAPABILITY_IAM"],
            Parameters=[dict(ParameterKey=k, ParameterValue=v) for k, v in params.items()])
        cf.get_waiter(f"stack_{operation}_complete").wait(StackName=stack, WaiterConfig={"Delay": 6, "MaxAttempts": 150})
    except ClientError as exc:
        if "No updates are to be performed" not in str(exc):
            raise
    info = cf.describe_stacks(StackName=stack)["Stacks"][0]
    url = next(o["OutputValue"] for o in info["Outputs"] if o["OutputKey"] == "PhoneUrl")
    print("HTTPS endpoint", url)
    with httpx.Client(base_url=url, timeout=30) as client:
        assert client.get("/api/state").status_code == 401
        assert client.post("/login", data={"code": code}).status_code == 303
        assert "Sarathi Voice Agent" in client.get("/").raise_for_status().text
        assert client.get("/api/config").raise_for_status().json()["brainProvider"] == "bedrock"
        assert client.get("/api/state").raise_for_status().json()["cane"]["connected"] is False
        client.get("/static/pcm-vad-processor.js").raise_for_status()
        client.post("/api/nav", json={"action": "stop"}).raise_for_status()
    sys.path.insert(0, str(build / "tools"))
    import qrcode
    from qrcode.image.svg import SvgPathFillImage
    qrcode.make(url + "#" + code, image_factory=SvgPathFillImage).save(str(build / "private-phone.svg"))
    print("Verified. Scan build/private-phone.svg privately.")


if __name__ == "__main__":
    package()
    if "--package-only" not in sys.argv:
        deploy()
