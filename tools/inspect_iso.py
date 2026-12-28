#!/usr/bin/env python3
"""Read-only GameCube disc inventory. No game data is uploaded."""
import argparse, hashlib, json, struct
from pathlib import Path

def inspect(path, out):
    size = path.stat().st_size
    with path.open("rb") as f:
        def read(off, n):
            if off < 0 or n < 0 or off+n > size:
                raise ValueError("Range outside image")
            f.seek(off)
            b=f.read(n)
            if len(b)!=n: raise ValueError("Short read")
            return b
        h=read(0,0x440)
        if h[0x1c:0x20]!=bytes.fromhex("c2339f3d"):
            raise ValueError("Not a raw GameCube ISO")
        dol,fst,fsz=struct.unpack_from(">III",h,0x420)
        d=read(dol,0x100)
        offsets=struct.unpack_from(">18I",d,0)
        lengths=struct.unpack_from(">18I",d,0x90)
        end=max([0x100]+[o+n for o,n in zip(offsets,lengths) if n])
        if end>64*1024*1024: raise ValueError("Invalid DOL size")
        data=read(dol,end)
        if fsz>64*1024*1024: raise ValueError("Invalid FST size")
        table=read(fst,fsz)
        count=struct.unpack_from(">I",table,8)[0]
        if count<1 or count*12>len(table): raise ValueError("Invalid FST")
        modules=[]
        for i in range(1,count):
            flags,off,n=struct.unpack_from(">III",table,i*12)
            if flags>>24: continue
            start=count*12+(flags&0xffffff)
            stop=table.find(b"\0",start)
            if stop<0 or start>=len(table): raise ValueError("Invalid FST name")
            name=table[start:stop].decode("ascii","replace")
            if name.lower().endswith(".rel"): modules.append({"name":name,"offset":off,"size":n})
        report={"game_id":h[:6].decode("ascii","replace"),"disc":h[6]+1,"revision":h[7],"iso_bytes":size,"dol_offset":dol,"dol_bytes":end,"dol_sha256":hashlib.sha256(data).hexdigest(),"fst_entries":count,"rel_modules":modules}
        out.mkdir(parents=True,exist_ok=True)
        (out/"report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        if args.extract: (out/"main.dol").write_bytes(data)
        print(json.dumps(report,indent=2))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("iso",type=Path)
    p.add_argument("--out",type=Path,default=Path("diagnostics"))
    p.add_argument("--extract",action="store_true")
    args=p.parse_args()
    inspect(args.iso,args.out)
