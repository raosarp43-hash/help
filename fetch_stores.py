import json,urllib.request,gzip,zlib
B="https://magnit.ru/webgate"
def post(b):
    req=urllib.request.Request(B+"/v1/stores-facade/search/detail",data=json.dumps(b).encode(),headers={"Content-Type":"application/json","User-Agent":"Mozilla/5.0","Accept":"application/json"})
    r=urllib.request.urlopen(req,timeout=60)
    raw=r.read()
    enc=r.headers.get("Content-Encoding","")
    if "gzip" in enc or raw[:2]==b"\x1f\x8b": raw=gzip.decompress(raw)
    elif "deflate" in enc: raw=zlib.decompress(raw,-15)
    return json.loads(raw.decode("utf-8"))
body={"filters":{"geo":{"typeName":"box","leftTopPoint":{"latitude":47.45,"longitude":39.20},"rightBottomPoint":{"latitude":47.00,"longitude":40.30}},"storeTypeListV2":["MM","MM_MINI","GM","DG","MO","ME","MC","DARKSTORE","ZARYAD"]},"pagination":{"offset":0,"size":50},"sorting":{"sortBy":"SORT_BY_CITY","sortType":"SORT_TYPE_ASC"}}
allst=[];off=0
while True:
    body["pagination"]["offset"]=off
    r=post(body); data=r.get("data",[]); allst+=data; tot=r.get("totalCount")
    if len(data)<50 or len(allst)>=tot: break
    off+=50
print("total",len(allst),"totalCount",tot)
json.dump(allst,open("stores.json","w"),ensure_ascii=False)
from collections import Counter
print("cityFiasId:",Counter(s.get("cityFiasId") for s in allst))
print("storeTypeV2:",Counter(s.get("storeTypeV2") for s in allst))
