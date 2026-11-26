#!/usr/bin/env python3
"""FitFresh local MVP server. Demo only; not production-hardened."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import json, os, uuid, datetime, threading

ROOT=os.path.dirname(os.path.abspath(__file__))
STATIC=ROOT
DB=os.path.join(ROOT,"data.json")
LOCK=threading.Lock()
PINS={"admin":"1234","seller":"3333","delivery":"2222"}

SEED=[
 {"id":1,"name":"Orange Sunshine","category":"Juices","description":"Fresh orange juice · 250 ml","price":89,"stock":30,"emoji":"🍊","brand":"FitFresh","active":True},
 {"id":2,"name":"Watermelon Cooler","category":"Juices","description":"Watermelon juice · 300 ml","price":79,"stock":25,"emoji":"🍉","brand":"FitFresh","active":True},
 {"id":3,"name":"Green Glow Juice","category":"Juices","description":"Apple, cucumber & spinach · 250 ml","price":119,"stock":18,"emoji":"🥒","brand":"FitFresh","active":True},
 {"id":4,"name":"Mango Smoothie","category":"Smoothies","description":"Mango smoothie · 300 ml","price":139,"stock":20,"emoji":"🥭","brand":"FitFresh","active":True},
 {"id":5,"name":"Berry Blast","category":"Smoothies","description":"Mixed berry smoothie · 300 ml","price":159,"stock":15,"emoji":"🫐","brand":"FitFresh","active":True},
 {"id":6,"name":"Spark Energy","category":"Energy","description":"Citrus energy drink · 250 ml","price":110,"stock":40,"emoji":"⚡","brand":"Partner brand","active":True},
 {"id":7,"name":"Protein Shake","category":"Protein","description":"Chocolate · 250 ml","price":149,"stock":22,"emoji":"🥛","brand":"Partner brand","active":True},
 {"id":8,"name":"Coconut Water","category":"Hydration","description":"Tender coconut water · 300 ml","price":99,"stock":35,"emoji":"🥥","brand":"Partner brand","active":True},
 {"id":9,"name":"Fresh Apple Pack","category":"Fruits","description":"Fresh apples · 4 pcs","price":129,"stock":12,"emoji":"🍎","brand":"Local seller","active":True},
 {"id":10,"name":"Trail Mix","category":"Snacks","description":"Nuts & seeds · 100 g","price":119,"stock":16,"emoji":"🥜","brand":"Partner brand","active":True}
]
def load_db():
    if not os.path.exists(DB):
        save_db({"products":SEED,"orders":[],"next_id":11})
    with open(DB,encoding="utf-8") as f: return json.load(f)
def save_db(d):
    tmp=DB+".tmp"
    with open(tmp,"w",encoding="utf-8") as f: json.dump(d,f,ensure_ascii=False,indent=2)
    os.replace(tmp,DB)
load_db()

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw): super().__init__(*a,directory=STATIC,**kw)
    def log_message(self,fmt,*args): print("%s - %s"%(self.address_string(),fmt%args))
    def send_json(self,obj,status=200):
        raw=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Content-Length",str(len(raw))); self.send_header("Access-Control-Allow-Origin","*")
        self.end_headers(); self.wfile.write(raw)
    def body(self):
        n=int(self.headers.get("Content-Length","0") or 0)
        return json.loads(self.rfile.read(n) or b"{}")
    def authorized(self,role):
        try:
            d=self.body()
        except: d={}
        return d
    def do_OPTIONS(self):
        self.send_response(204); self.send_header("Access-Control-Allow-Origin","*")
        self.send_header("Access-Control-Allow-Headers","Content-Type, X-FitFresh-Role, X-FitFresh-Pin")
        self.send_header("Access-Control-Allow-Methods","GET, POST, PATCH, OPTIONS"); self.end_headers()
    def do_GET(self):
        u=urlparse(self.path)
        if u.path=="/api/products":
            with LOCK: d=load_db()
            return self.send_json([p for p in d["products"] if p.get("active",True)])
        if u.path=="/api/orders":
            role=self.headers.get("X-FitFresh-Role","")
            pin=self.headers.get("X-FitFresh-Pin","")
            if role not in ("admin","seller","delivery") or PINS.get(role)!=pin:
                return self.send_json({"error":"Access denied"},401)
            with LOCK: d=load_db()
            orders=d["orders"]
            if role=="delivery": orders=[o for o in orders if o.get("status") in ("Ready for pickup","Out for delivery")]
            return self.send_json(orders)
        if u.path=="/api/health": return self.send_json({"ok":True,"service":"FitFresh MVP"})
        return super().do_GET()
    def do_POST(self):
        u=urlparse(self.path)
        try: data=self.body()
        except: return self.send_json({"error":"Invalid JSON"},400)
        if u.path=="/api/orders":
            name=str(data.get("name","")).strip(); phone=str(data.get("phone","")).strip()
            address=str(data.get("address","")).strip(); items=data.get("items",[])
            if not name or len(phone)<10 or not address or not items:
                return self.send_json({"error":"Name, valid phone, address and basket are required."},400)
            with LOCK:
                d=load_db(); lines=[]; total=0
                for it in items:
                    try: pid=int(it["id"]); qty=int(it["qty"])
                    except: continue
                    p=next((x for x in d["products"] if x["id"]==pid and x.get("active",True)),None)
                    if not p or qty<1 or p["stock"]<qty:
                        return self.send_json({"error":f'{p["name"] if p else "A product"} is unavailable or has insufficient stock.'},409)
                    lines.append({"id":pid,"name":p["name"],"emoji":p["emoji"],"price":p["price"],"qty":qty})
                    total+=p["price"]*qty
                if not lines: return self.send_json({"error":"Basket is empty"},400)
                for line in lines:
                    p=next(x for x in d["products"] if x["id"]==line["id"]); p["stock"]-=line["qty"]
                oid="FF-"+uuid.uuid4().hex[:7].upper()
                order={"id":oid,"created_at":datetime.datetime.now().isoformat(timespec="minutes"),
                       "customer":name,"phone":phone,"address":address,"items":lines,"total":total,
                       "payment":data.get("payment","COD"),"payment_status":"Pay on delivery" if data.get("payment","COD")=="COD" else "Pending manual UPI",
                       "status":"New order","delivery_partner":"","notes":""}
                d["orders"].insert(0,order); save_db(d)
            return self.send_json({"ok":True,"order":order},201)
        if u.path=="/api/products":
            role=self.headers.get("X-FitFresh-Role",""); pin=self.headers.get("X-FitFresh-Pin","")
            if role not in ("admin","seller") or PINS.get(role)!=pin: return self.send_json({"error":"Access denied"},401)
            name=str(data.get("name","")).strip()
            try: price=int(data.get("price")); stock=int(data.get("stock"))
            except: return self.send_json({"error":"Price and stock must be numbers"},400)
            if not name or price<1 or stock<0: return self.send_json({"error":"Enter valid product details"},400)
            with LOCK:
                d=load_db(); p={"id":d["next_id"],"name":name,"category":data.get("category","Other"),
                    "description":data.get("description",""),"price":price,"stock":stock,
                    "emoji":data.get("emoji","🥤"),"brand":data.get("brand","Local seller"),"active":True}
                d["next_id"]+=1; d["products"].append(p); save_db(d)
            return self.send_json({"ok":True,"product":p},201)
        return self.send_json({"error":"Not found"},404)
    def do_PATCH(self):
        u=urlparse(self.path); role=self.headers.get("X-FitFresh-Role",""); pin=self.headers.get("X-FitFresh-Pin","")
        if role not in ("admin","delivery") or PINS.get(role)!=pin: return self.send_json({"error":"Access denied"},401)
        try: data=self.body()
        except: return self.send_json({"error":"Invalid JSON"},400)
        oid=u.path.rsplit("/",1)[-1]
        allowed=["Accepted","Preparing","Ready for pickup","Out for delivery","Delivered","Cancelled"]
        status=data.get("status")
        if status not in allowed: return self.send_json({"error":"Invalid order status"},400)
        with LOCK:
            d=load_db(); order=next((o for o in d["orders"] if o["id"]==oid),None)
            if not order:return self.send_json({"error":"Order not found"},404)
            order["status"]=status
            if data.get("delivery_partner"): order["delivery_partner"]=str(data["delivery_partner"])
            save_db(d)
        return self.send_json({"ok":True,"order":order})
    def do_PUT(self):
        u=urlparse(self.path)
        if u.path.startswith("/api/products/"):
            role=self.headers.get("X-FitFresh-Role",""); pin=self.headers.get("X-FitFresh-Pin","")
            if role not in ("admin","seller") or PINS.get(role)!=pin:return self.send_json({"error":"Access denied"},401)
            try:data=self.body(); pid=int(u.path.rsplit("/",1)[-1])
            except:return self.send_json({"error":"Invalid input"},400)
            with LOCK:
                d=load_db(); p=next((x for x in d["products"] if x["id"]==pid),None)
                if not p:return self.send_json({"error":"Product not found"},404)
                for k in ("price","stock","name","category","description","brand","active"):
                    if k in data:p[k]=data[k]
                save_db(d)
            return self.send_json({"ok":True,"product":p})
        return self.send_json({"error":"Not found"},404)

if __name__=="__main__":
    print("\\nFitFresh MVP running at http://localhost:8000")
    print("Admin PIN 1234 | Seller PIN 3333 | Delivery PIN 2222")
    port=int(os.environ.get("PORT", "8000"))
    ThreadingHTTPServer(("0.0.0.0",port),Handler).serve_forever()
