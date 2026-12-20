import asyncio,json,struct
from bleak import BleakScanner,BleakClient
SERVICE='bf081120-5aaa-4911-a231-8885a4115210'
CHAR='bf081121-5aaa-4911-a231-8885a4115210'
def decode(data):
    if len(data)!=56 or data[0]!=2 or data[1]>1:return None
    boot,fs,gs,ft,gt,floor=struct.unpack_from('<IIIIIH',data,2)
    if not boot or gs!=fs+1 or not 0<=gt-ft<=150:return None
    common=dict(schema=2,session=format(boot,'x'))
    return [dict(**common,kind='vl53l0x',seq=fs,tick_ms=ft,raw_mm=floor,timeout=bool(data[1])),dict(**common,kind='vl53l5cx',seq=gs,tick_ms=gt,shape=[4,4],order='serial_row_major',raw_mm=[None if v==65535 else v for v in struct.unpack_from('<16H',data,24)])]
async def main():
    device=await BleakScanner.find_device_by_filter(lambda _,a:SERVICE in a.service_uuids or a.local_name=='Sarathi-Sensors',timeout=10)
    if not device:return
    async with BleakClient(device,timeout=15) as client:
        last=None
        while client.is_connected:
            rows=decode(await client.read_gatt_char(CHAR,use_cached=False))
            if rows:
                current=(rows[1]['session'],rows[1]['seq'])
                if current!=last:print(json.dumps(rows),flush=True);last=current
            await asyncio.sleep(.14)
if __name__=='__main__':asyncio.run(main())
