import json,urllib.request,gzip,zlib,time
from concurrent.futures import ThreadPoolExecutor
B="https://magnit.ru/webgate"
PROD="1919991368"
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36","Accept":"application/json"}

def get(url):
    for _ in range(3):
        try:
            req=urllib.request.Request(url,headers=UA)
            r=urllib.request.urlopen(req,timeout=40); raw=r.read()
            enc=r.headers.get("Content-Encoding","")
            if "gzip" in enc or raw[:2]==b"\x1f\x8b": raw=gzip.decompress(raw)
            elif "deflate" in enc: raw=zlib.decompress(raw,-15)
            return json.loads(raw.decode("utf-8"))
        except Exception as e:
            time.sleep(0.5)
    return None

def post(url,body):
    for _ in range(3):
        try:
            req=urllib.request.Request(url,data=json.dumps(body).encode(),headers={**UA,"Content-Type":"application/json"})
            r=urllib.request.urlopen(req,timeout=60); raw=r.read()
            enc=r.headers.get("Content-Encoding","")
            if "gzip" in enc or raw[:2]==b"\x1f\x8b": raw=gzip.decompress(raw)
            return json.loads(raw.decode("utf-8"))
        except Exception as e:
            time.sleep(0.5)
    return None

# wide box to ensure completeness
body={"filters":{"geo":{"typeName":"box","leftTopPoint":{"latitude":47.7,"longitude":38.4},"rightBottomPoint":{"latitude":46.8,"longitude":41.0}},"storeTypeListV2":["MM","MM_MINI","GM","DG","MO","ME","MC","DARKSTORE","ZARYAD"]},"pagination":{"offset":0,"size":50},"sorting":{"sortBy":"SORT_BY_CITY","sortType":"SORT_TYPE_ASC"}}
allst=[];off=0
while True:
    body["pagination"]["offset"]=off
    r=post(B+"/v1/stores-facade/search/detail",body)
    data=r.get("data",[]); allst+=data; tot=r.get("totalCount")
    if len(data)<50 or len(allst)>=tot: break
    off+=50
ROS="c1cfe4b9-f7c2-423c-abfa-6ed1c05a15c5"
ros=[s for s in allst if s.get("cityFiasId")==ROS]
print("total stores",len(allst),"rostov",len(ros))
json.dump(ros,open("rostov_stores.json","w"),ensure_ascii=False)

def price(s):
    code=s["externalId"]["storeCode"]
    d=get(f"{B}/v2/goods/{PROD}/stores/{code}?storetype=1&catalogtype=1")
    if not d or "price" not in d: return {"code":code,"err":(d or {}).get("code") if d else "none"}
    return {"code":code,"price":d.get("price"),"old":d.get("promotion",{}).get("oldPrice"),"qty":d.get("quantity"),"missing":d.get("isMissing"),"name":d.get("name"),"storeCodeResp":d.get("storeCode")}

with ThreadPoolExecutor(max_workers=8) as ex:
    res=list(ex.map(price,ros))
json.dump(res,open("prices.json","w"),ensure_ascii=False)
ok=[r for r in res if "price" in r]
print("queried",len(res),"ok",len(ok))
from collections import Counter
print("price distribution (kopecks):",Counter(r["price"] for r in ok).most_common(20))
under=[r for r in ok if r["price"]<9000]
print("under 90 rub:",len(under))
for r in under: print("  ",r["code"],r["price"],r["missing"],r["qty"])
