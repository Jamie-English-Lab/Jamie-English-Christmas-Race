"""Jamie English Christmas multiplayer race - online deployment edition.
Uses Python standard library only. Designed for Render Web Services.
"""
import json
import os
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT = int(os.environ.get("PORT", "8765"))
HOST = "0.0.0.0"
TEACHER_PIN = os.environ.get("JAMIE_TEACHER_PIN", "JamieRace2026!")
ROOM_CODE = secrets.token_urlsafe(8)

lock = threading.Lock()
room = {
    "phase": "lobby",
    "players": {},
    "winners": [],
    "winner_count": 3,
    "prize": "크리스마스 선물",
}
palette = ["#d52d42", "#ee922b", "#e2bf35", "#42a35a", "#21a6a5", "#4779d1",
           "#9560c5", "#d9679a", "#8caa3e", "#d45e38", "#32977d", "#b34b76"]


def snapshot():
    with lock:
        return {
            "phase": room["phase"],
            "players": [
                {k: p[k] for k in ("id", "name", "color", "x", "progress", "finished", "rank")}
                for p in room["players"].values()
            ],
            "winners": list(room["winners"]),
            "prize": room["prize"],
        }


def valid_room(code):
    return secrets.compare_digest(str(code or ""), ROOM_CODE)


def physics():
    while True:
        time.sleep(0.07)
        with lock:
            if room["phase"] != "race":
                continue
            for p in room["players"].values():
                if p["finished"]:
                    continue
                fresh = time.time() - p["touch"] < 0.4
                p["x"] = max(0.06, min(0.94, p["x"] + (p["steer"] * 0.012 if fresh else 0) + (0.5 - p["x"]) * 0.001))
                p["progress"] = min(1, p["progress"] + (0.0034 + (0.0035 if p["boost"] and fresh else 0)))
                if p["progress"] >= 1:
                    p["finished"] = True
                    p["rank"] = len(room["winners"]) + 1
                    room["winners"].append({"rank": p["rank"], "name": p["name"]})
            if len(room["winners"]) >= room["winner_count"] or (room["players"] and all(p["finished"] for p in room["players"].values())):
                room["phase"] = "finished"


threading.Thread(target=physics, daemon=True).start()

TEACHER = r'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Jamie English Christmas Race</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/qrcodejs/1.0.0/qrcode.min.js"></script>
<style>
*{box-sizing:border-box}body{margin:0;background:radial-gradient(#28654a,#082d23);font-family:Arial,sans-serif;color:#173d2d}
header{text-align:center;background:linear-gradient(120deg,#8d1727,#c43140,#8d1727);color:#fff0c9;padding:18px;border-bottom:5px solid #e5c16a}
.brand{font:bold clamp(25px,4vw,42px) Georgia;letter-spacing:3px}h1{font:bold clamp(24px,4vw,40px) Georgia;margin:5px}
main{max-width:1300px;margin:16px auto;padding:0 12px;display:grid;grid-template-columns:1.45fr .8fr;gap:14px}
.card{background:#fff8e7;border:4px solid #d9b45d;border-radius:20px;overflow:hidden;box-shadow:0 10px 25px #0005}
h2{background:#0d5038;color:#ffe9b5;text-align:center;margin:0;padding:12px;font:bold 23px Georgia}
canvas{width:100%;height:auto;display:block}.side{padding:15px}.qrrow{display:flex;align-items:center;justify-content:center;gap:12px;background:white;padding:12px;border-radius:12px;flex-wrap:wrap}
#qr{padding:6px;background:#fff}#url{font-size:12px;overflow-wrap:anywhere;max-width:200px}#status{background:#eee2c4;border-radius:10px;padding:10px;text-align:center;font-weight:bold;margin:10px 0}
button{border:0;border-radius:12px;padding:13px;font-size:16px;font-weight:bold;cursor:pointer}.start{background:linear-gradient(#d93d47,#a71b2b);color:white;width:100%;font-size:22px;margin:10px 0}.next{background:#0d5439;color:#fff1c7;width:100%}
.rank{background:white;border:2px solid #e0c77f;border-radius:10px;padding:9px;margin:6px 0}label{display:block;margin:10px 0;font-weight:bold}input{padding:10px;border:1px solid #cdbb90;border-radius:8px;font-size:16px}
#adminGate{max-width:560px;margin:28px auto;padding:22px;background:#fff8e7;border:4px solid #d9b45d;border-radius:18px;text-align:center}#adminGate input{width:100%;margin:10px 0}#adminGate button{background:#0d5439;color:white;width:100%}#adminArea{display:none}
.copy{background:#e8d7ae;color:#3d321c;margin-top:8px}.note{font-size:13px;line-height:1.5;color:#665b43}
@media(max-width:850px){main{grid-template-columns:1fr}}
</style></head><body>
<header><div class="brand">JAMIE ENGLISH</div><h1>🎄 CHRISTMAS PARTY 🎄</h1>CHRISTMAS ORNAMENT RACE · PLAY TOGETHER!</header>
<section id="adminGate"><h2>TEACHER ACCESS</h2><p>선생님 PIN을 입력하면 학생용 QR 코드와 게임 관리 화면이 열립니다.</p><input id="pin" type="password" placeholder="선생님 PIN" autocomplete="current-password"><button id="connect">게임 관리 화면 열기</button><p id="gateMsg" class="note">PIN은 배포 설정에서 지정한 값입니다.</p></section>
<main id="adminArea"><section class="card"><h2>🏁 LIVE ORNAMENT RACE 🏁</h2><canvas id="board" width="900" height="1020"></canvas></section>
<aside class="card side"><h2>📱 SCAN TO JOIN</h2><p>학생들은 학원 Wi-Fi 또는 휴대폰 데이터를 사용해 QR 코드로 접속할 수 있습니다.</p>
<div class="qrrow"><div id="qr"></div><div><b>JOIN THE RACE!</b><div id="url"></div><div><b>ROOM:</b> <span id="roomCode"></span></div><button class="copy" id="copyLink">학생 링크 복사</button></div></div>
<div id="status">참가자를 기다리는 중</div><b>참가자 명단</b><div id="players">아직 참가자가 없습니다.</div>
<label>시상 인원 <input id="wc" type="number" min="1" max="10" value="3" style="width:75px"></label>
<label>경품 이름 <input id="prize" value="크리스마스 선물" style="width:100%"></label>
<button class="start" id="start">🎄 레이스 시작!</button><button class="next" id="reset">다음 라운드 / 초기화</button>
<h3>🏆 결과</h3><div id="results"><div class="rank">아직 결과가 없습니다.</div></div><p><button id="copyResults">결과 복사</button></p>
<p class="note">학생 이름과 경기 결과는 현재 서버 메모리에만 임시 저장됩니다. 서버가 재시작되면 초기화됩니다. 게임을 진행하는 동안 이 선생님 화면을 열어두세요.</p></aside></main>
<script>
let state=null,teacherPin='',joinUrl='',roomCode='',pollTimer=null;const c=document.getElementById('board'),g=c.getContext('2d');
function draw(){g.clearRect(0,0,900,1020);let bg=g.createLinearGradient(0,0,0,1020);bg.addColorStop(0,'#fffdf4');bg.addColorStop(1,'#f0dfb9');g.fillStyle=bg;g.fillRect(0,0,900,1020);
for(let xx of [18,867]){g.fillStyle='#b92535';g.fillRect(xx,0,15,1020);for(let y=0;y<1020;y+=45){g.fillStyle='#fff3dc';g.fillRect(xx,y,15,20)}}
g.fillStyle='#0d5038';g.fillRect(45,90,810,8);g.font='bold 28px Georgia';g.textAlign='center';g.fillText('❄ START ❄',450,75);
for(let r=0;r<10;r++)for(let k=0;k<9;k++){g.beginPath();g.arc(90+k*90+(r%2?45:0),180+r*68,8,0,7);g.fillStyle='#d9ad4d';g.fill();g.strokeStyle='#fff0bd';g.lineWidth=3;g.stroke()}
[['🎁',240,460],['🎁',660,560],['🎄',450,740]].forEach(a=>{g.font='48px serif';g.fillText(a[0],a[1],a[2])});
g.fillStyle='#b92535';g.fillRect(45,920,810,10);g.fillStyle='#9d1e2e';g.font='bold 30px Georgia';g.fillText('🏁 FINISH 🏁',450,965);
for(let i=0;i<6;i++){g.fillStyle=i===0?'#d6aa39':'#0d5038';g.beginPath();g.roundRect(48+i*137,970,122,42,10);g.fill();g.fillStyle='white';g.font='bold 20px Arial';g.fillText(['1st','2nd','3rd','4th','5th','6th'][i],109+i*137,998)}
if(state)state.players.forEach(p=>{let xx=65+p.x*770,yy=120+p.progress*780;g.beginPath();g.arc(xx,yy,24,0,7);g.fillStyle=p.color;g.fill();g.strokeStyle='#ffe7a4';g.lineWidth=4;g.stroke();g.fillStyle='white';g.font='bold 12px Arial';g.fillText(p.name.slice(0,6),xx,yy+4)})}
async function poll(){try{state=await(await fetch('/api/state?room='+encodeURIComponent(roomCode),{headers:{'X-Teacher-Pin':teacherPin}})).json();if(!state.players)throw Error('관리 인증이 만료됐어요. 새로고침 후 PIN을 다시 입력해 주세요.');document.getElementById('players').innerHTML=state.players.map(p=>`<div class="rank">${esc(p.name)}${p.finished?' 🏁 '+p.rank+'등':''}</div>`).join('')||'아직 참가자가 없습니다.';document.getElementById('status').textContent=state.phase==='lobby'?`참가자 ${state.players.length}명 · 대기 중`:state.phase==='race'?'레이스 진행 중!':'레이스 종료!';document.getElementById('results').innerHTML=state.winners.map(w=>`<div class="rank">${w.rank}등 🏆 ${esc(w.name)}</div>`).join('')||'<div class="rank">아직 결과가 없습니다.</div>';draw()}catch(e){document.getElementById('status').textContent=e.message}}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function connect(){teacherPin=document.getElementById('pin').value;try{let r=await fetch('/api/info',{headers:{'X-Teacher-Pin':teacherPin}}),d=await r.json();if(!r.ok)throw Error(d.error||'PIN을 확인해 주세요.');joinUrl=d.join_url;roomCode=d.room_code;document.getElementById('url').textContent=joinUrl;document.getElementById('roomCode').textContent=roomCode;document.getElementById('qr').innerHTML='';if(window.QRCode)new QRCode(document.getElementById('qr'),{text:joinUrl,width:150,height:150});document.getElementById('adminGate').style.display='none';document.getElementById('adminArea').style.display='grid';poll();pollTimer=setInterval(poll,250)}catch(e){document.getElementById('gateMsg').textContent=e.message}}
document.getElementById('connect').onclick=connect;document.getElementById('pin').addEventListener('keydown',e=>{if(e.key==='Enter')connect()});
async function adminPost(path,data={}){let r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Teacher-Pin':teacherPin},body:JSON.stringify(data)}),d=await r.json();if(!r.ok)throw Error(d.error||'요청을 처리하지 못했어요.');return d}
document.getElementById('start').onclick=async()=>{try{await adminPost('/api/start');poll()}catch(e){alert(e.message)}};
document.getElementById('reset').onclick=async()=>{try{await adminPost('/api/reset',{winner_count:+document.getElementById('wc').value||3,prize:document.getElementById('prize').value});poll()}catch(e){alert(e.message)}};
document.getElementById('copyLink').onclick=()=>navigator.clipboard?.writeText(joinUrl).then(()=>alert('학생 링크를 복사했어요.')).catch(()=>alert(joinUrl));
document.getElementById('copyResults').onclick=()=>{let t=(state?.winners||[]).map(w=>`${w.rank}등 ${w.name}`).join('\n');navigator.clipboard?.writeText(t).then(()=>alert('결과를 복사했어요.')).catch(()=>alert(t))};
</script></body></html>'''

PLAYER = r'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"><title>Jamie Race Player</title>
<style>*{box-sizing:border-box}body{margin:0;min-height:100vh;text-align:center;padding:18px;background:linear-gradient(#8e1727,#c83b45 55%,#0d5439);font-family:Arial,sans-serif;color:#fff4d8}.card{max-width:460px;margin:auto;padding:22px;background:#fff8e8;color:#17442f;border:4px solid #e5c16b;border-radius:22px;box-shadow:0 10px 25px #0005}.brand{font:bold 24px Georgia;letter-spacing:2px}h1{font:bold 27px Georgia;margin:7px}input{width:100%;padding:15px;border:2px solid #d8c38f;border-radius:12px;font-size:20px;text-align:center}button{border:0;border-radius:16px;font-size:23px;font-weight:bold;padding:18px;touch-action:none}.join{width:100%;margin-top:12px;background:#0d5439;color:#fff1c7}.controls{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}.controls button{height:105px;background:linear-gradient(#f3d277,#c28c2d);color:#49320b}#boost{width:100%;height:66px;margin-top:12px;background:linear-gradient(#d94349,#a7192b);color:white}#msg{font-weight:bold;margin:15px 0;color:#0d5038}.track{height:18px;background:#e4d8bb;border-radius:20px;overflow:hidden}.bar{height:100%;width:0;background:linear-gradient(90deg,#168054,#e5b83e)}small{color:#69715f}</style></head><body><div class="card"><div class="brand">JAMIE ENGLISH</div><h1>🎄 CHRISTMAS PARTY 🎄</h1><h2>YOUR ORNAMENT RACE</h2>
<div id="join"><p>이름을 입력하고 참가하세요!</p><input id="name" maxlength="14" placeholder="내 이름" autocomplete="nickname"><button class="join" id="enter">🎁 참가하기</button></div>
<div id="game" hidden><h2 id="hello"></h2><div id="msg">선생님이 시작할 때까지 기다려 주세요.</div><div class="track"><div class="bar" id="bar"></div></div><div class="controls"><button id="left">⬅️</button><button id="right">➡️</button></div><button id="boost">⚡ BOOST! 달리기</button><p><small>좌우 버튼으로 방향을 조절하고 BOOST를 눌러 앞으로 가세요!</small></p></div></div>
<script>
const roomCode=new URLSearchParams(location.search).get('room')||'';let pid=null,playerToken='',steer=0,boost=false;
async function post(url,data){let r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,room:roomCode})}),d=await r.json();if(!r.ok)throw Error(d.error||'오류');return d}
document.getElementById('enter').onclick=async()=>{try{if(!roomCode)throw Error('선생님이 보내준 참가 링크로 다시 접속해 주세요.');let d=await post('/api/join',{name:document.getElementById('name').value});pid=d.id;playerToken=d.token;document.getElementById('join').hidden=true;document.getElementById('game').hidden=false;document.getElementById('hello').textContent='🎄 '+d.name+' 선수, 준비!';poll()}catch(e){alert(e.message)}};
function bind(id,s,b){let el=document.getElementById(id),down=e=>{e.preventDefault();steer=s;boost=!!b;send()},up=e=>{e.preventDefault();if(b)boost=false;else steer=0;send()};el.addEventListener('pointerdown',down);['pointerup','pointercancel','pointerleave'].forEach(v=>el.addEventListener(v,up))}
async function send(){if(pid)try{await post('/api/control',{id:pid,token:playerToken,steer,boost})}catch(e){}}
bind('left',-1,false);bind('right',1,false);bind('boost',0,true);setInterval(()=>{if(pid&&(steer!==0||boost))send()},140);
async function poll(){if(!pid)return;try{let r=await fetch('/api/state?room='+encodeURIComponent(roomCode)),s=await r.json(),p=s.players?.find(v=>v.id===pid);if(!r.ok||!p){document.getElementById('msg').textContent=s.error||'참가 정보가 초기화됐어요. 선생님께 다시 참가 링크를 받아 주세요.';return}document.getElementById('bar').style.width=(p.progress*100)+'%';document.getElementById('msg').textContent=s.phase==='lobby'?'선생님이 레이스를 시작할 때까지 기다려 주세요!':s.phase==='race'?(p.finished?'결승선 통과! 🎉':'좌우로 움직이고 BOOST!'):(p.finished?`축하해요! ${p.rank}등입니다!`:'레이스가 끝났어요!')}catch(e){document.getElementById('msg').textContent='연결이 잠시 끊겼어요. 다시 연결 중입니다.'}setTimeout(poll,350)}
</script></body></html>'''


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 10000:
            raise ValueError("요청 크기가 너무 큽니다.")
        return json.loads(self.rfile.read(length) or b"{}")

    def is_teacher(self):
        supplied = self.headers.get("X-Teacher-Pin", "")
        return secrets.compare_digest(supplied, TEACHER_PIN)

    def room_from_query(self):
        return parse_qs(urlparse(self.path).query).get("room", [""])[0]

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/health":
            return self.send_json({"ok": True})
        if path == "/api/info":
            if not self.is_teacher():
                return self.send_json({"error": "선생님 PIN이 올바르지 않습니다."}, 403)
            host = self.headers.get("Host", "localhost")
            proto = self.headers.get("X-Forwarded-Proto", "http").split(",")[0].strip()
            join_url = f"{proto}://{host}/play?room={ROOM_CODE}"
            return self.send_json({"join_url": join_url, "room_code": ROOM_CODE})
        if path == "/api/state":
            if not valid_room(self.room_from_query()):
                return self.send_json({"error": "참가 링크가 올바르지 않습니다."}, 403)
            return self.send_json(snapshot())
        if path in ("/", "/teacher"):
            page = TEACHER
        elif path == "/play":
            page = PLAYER
        else:
            self.send_error(404)
            return
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self.read_body()
        except Exception:
            return self.send_json({"error": "요청 내용을 읽을 수 없습니다."}, 400)

        if path in ("/api/start", "/api/reset") and not self.is_teacher():
            return self.send_json({"error": "선생님 PIN 인증이 필요합니다."}, 403)

        if path in ("/api/join", "/api/control") and not valid_room(data.get("room")):
            return self.send_json({"error": "참가 링크가 올바르지 않습니다. 선생님에게 새 링크를 받아 주세요."}, 403)

        if path == "/api/join":
            name = str(data.get("name", "")).strip()[:14]
            with lock:
                if room["phase"] != "lobby":
                    return self.send_json({"error": "레이스가 시작됐어요. 다음 라운드를 기다려 주세요."}, 409)
                if not name:
                    return self.send_json({"error": "이름을 입력해 주세요."}, 400)
                if any(p["name"] == name for p in room["players"].values()):
                    return self.send_json({"error": "같은 이름이 있어요. 이름 뒤에 숫자를 붙여 주세요."}, 409)
                pid = secrets.token_urlsafe(12)
                room["players"][pid] = {
                    "id": pid, "token": secrets.token_urlsafe(32), "name": name, "color": palette[len(room["players"]) % len(palette)],
                    "x": 0.5, "progress": 0.0, "finished": False, "rank": None,
                    "steer": 0, "boost": False, "touch": time.time(),
                }
            return self.send_json({"id": pid, "token": room["players"][pid]["token"], "name": name})

        if path == "/api/control":
            with lock:
                player = room["players"].get(str(data.get("id", "")))
                if not player or not secrets.compare_digest(str(data.get("token", "")), player["token"]):
                    return self.send_json({"error": "참가 인증이 만료됐어요. 다시 참가해 주세요."}, 403)
                try:
                    player["steer"] = max(-1, min(1, float(data.get("steer", 0))))
                except (TypeError, ValueError):
                    player["steer"] = 0
                player["boost"] = bool(data.get("boost"))
                player["touch"] = time.time()
            return self.send_json({"ok": True})

        if path == "/api/start":
            with lock:
                if not room["players"]:
                    return self.send_json({"error": "먼저 QR로 학생이 참가해야 해요."}, 400)
                room["phase"] = "race"
                room["winners"] = []
                for player in room["players"].values():
                    player.update({"x": 0.5, "progress": 0.0, "finished": False, "rank": None})
            return self.send_json({"ok": True})

        if path == "/api/reset":
            with lock:
                room["phase"] = "lobby"
                room["players"] = {}
                room["winners"] = []
                try:
                    room["winner_count"] = max(1, min(10, int(data.get("winner_count", 3))))
                except (TypeError, ValueError):
                    room["winner_count"] = 3
                room["prize"] = str(data.get("prize", "크리스마스 선물"))[:80]
            return self.send_json({"ok": True})

        return self.send_json({"error": "요청 경로를 찾을 수 없습니다."}, 404)


if __name__ == "__main__":
    print("\nJAMIE ENGLISH CHRISTMAS MULTIPLAYER RACE - ONLINE EDITION")
    print(f"Local teacher screen: http://localhost:{PORT}")
    print("For online deployment, use the public Render URL.")
    print("Teacher PIN is configured with JAMIE_TEACHER_PIN.")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Listening on {HOST}:{PORT}")
    server.serve_forever()
