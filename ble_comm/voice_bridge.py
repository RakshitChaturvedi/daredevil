"""Sarathi Python voice-agent adapter. No BLE dependency in offline mode."""
import asyncio, binascii, json, struct, time
from dataclasses import dataclass,asdict
SERVICE='bf081100-5aaa-4911-a231-8885a4115210'
TX=SERVICE.replace('1100','1101')
RX=SERVICE.replace('1100','1102')
NAMES='unknown clear obstacle possible_drop possible_step sensor_fault sonar_only disagreement stopped caution'.split()
SPEECH=['Calibration needed.', '', 'Obstacle ahead.', 'Possible drop. Stop.', 'Possible step. Stop.',
        'Sensor fault. Stop.', 'Object ahead. Stop.', 'Sensor disagreement. Stop.', 'Drive disabled.', 'Caution.']
def pack(payload):
    return payload+struct.pack('<H',binascii.crc_hqx(payload,65535))
@dataclass(frozen=True)
class Event:
    session:int
    sequence:int
    alert:str
    left_mm:int
    right_mm:int
    floor_mm:int
    sonar_mm:int
    pwm:int
    armed:bool
    heartbeat:bool
    speech:str
    missing:int
class Adapter:
    def __init__(self):
        self.sid=self.seq=self.last=None
        self.received=0
    def reply(self,stop=False):
        if self.seq is None:raise RuntimeError('No session')
        return pack(struct.pack('<BIHB',1,self.sid,self.seq,int(stop)))
    def parse(self,data):
        if len(data)!=20 or pack(data[:18])!=data:raise ValueError('CRC or length')
        ver,sid,seq,code,l,r,f,s,pwm,flags=struct.unpack('<BIHB4HbB',data[:18])
        if ver!=1 or not sid or code>=len(NAMES) or flags>3 or abs(pwm)>64 or max(l,r,f,s)>4000:
            raise ValueError('range')
        if self.sid is not None and sid!=self.sid:raise ValueError('session')
        delta=1 if self.seq is None else (seq-self.seq)&65535
        if not 0<delta<32768:raise ValueError('old')
        self.sid,self.seq=sid,seq
        speech=SPEECH[code] if self.last!=code else ''
        self.last=code
        self.received=time.monotonic()
        return Event(sid,seq,NAMES[code],l,r,f,s,pwm,bool(flags&1),bool(flags&2),speech,delta-1)

class VoiceBridge:
    """Pass a nonblocking callback accepting Event. Await stop() on a voice stop intent."""
    def __init__(self):
        self.adapter=Adapter()
        self.client=None
        self.lock=asyncio.Lock()
        self.halted=False
    async def stop(self):
        self.halted=True
        async with self.lock:
            if self.client is None or self.adapter.seq is None:raise ConnectionError('No active session')
            await self.client.write_gatt_char(RX,self.adapter.reply(True),response=True)
    async def run(self,address,on_event):
        from bleak import BleakClient
        self.adapter=Adapter()
        queue=asyncio.Queue(maxsize=1)
        def notify(_,data):
            if queue.full():queue.get_nowait()
            queue.put_nowait((time.monotonic(),bytes(data)))
        async with BleakClient(address,pair=True,timeout=60) as client:
            self.client=client
            try:
                await client.start_notify(TX,notify)
                while client.is_connected:
                    arrival,data=await asyncio.wait_for(queue.get(),.5 if self.adapter.seq is not None else 5)
                    try:e=self.adapter.parse(data)
                    except ValueError:continue
                    if time.monotonic()-arrival>.15:continue
                    async with self.lock:
                        await asyncio.wait_for(client.write_gatt_char(RX,self.adapter.reply(self.halted),response=True),.35)
                    on_event(e)
                raise ConnectionError('BLE disconnected')
            finally:self.client=None

async def main():
    import sys
    if len(sys.argv)==1:
        from bleak import BleakScanner
        for device in await BleakScanner.discover():
            if device.name=='Sarathi-S3':print(device.address)
    else:
        await VoiceBridge().run(sys.argv[1],lambda e:print(json.dumps(asdict(e)),flush=True))
if __name__=='__main__':asyncio.run(main())
