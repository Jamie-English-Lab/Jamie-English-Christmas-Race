"""Jamie English Christmas multiplayer race - online deployment edition.
Uses Python standard library only. Designed for Render Web Services.
"""
import json
import math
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
    "race_started_at": None,
}
palette = ["#d52d42", "#ee922b", "#e2bf35", "#42a35a", "#21a6a5", "#4779d1",
           "#9560c5", "#d9679a", "#8caa3e", "#d45e38", "#32977d", "#b34b76"]

# Shared obstacle course. Students see the same moving hazards in real time.
# x/width are normalized to the track width (0..1).
HAZARDS = [
    {"id": "h1a", "progress": 0.12, "x": 0.22, "width": 0.22, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "LASER GATE", "kind": "beam", "color": "#52f6d2"},
    {"id": "h1b", "progress": 0.12, "x": 0.79, "width": 0.22, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "LASER GATE", "kind": "beam", "color": "#52f6d2"},
    {"id": "h2", "progress": 0.23, "x": 0.50, "width": 0.17, "amp": 0.27, "speed": 1.25, "phase": 0.5, "label": "MOVING SWEEPER", "kind": "sweeper", "color": "#ff4e9b"},
    {"id": "h3a", "progress": 0.35, "x": 0.19, "width": 0.21, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "ENERGY BLOCK", "kind": "block", "color": "#ffb13b"},
    {"id": "h3b", "progress": 0.35, "x": 0.55, "width": 0.21, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "ENERGY BLOCK", "kind": "block", "color": "#ffb13b"},
    {"id": "h4", "progress": 0.47, "x": 0.50, "width": 0.16, "amp": 0.29, "speed": 1.65, "phase": 1.8, "label": "SPINNING BAR", "kind": "sweeper", "color": "#a88cff"},
    {"id": "h5a", "progress": 0.59, "x": 0.23, "width": 0.23, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "GIFT CRATE", "kind": "block", "color": "#ff6b6b"},
    {"id": "h5b", "progress": 0.59, "x": 0.80, "width": 0.22, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "GIFT CRATE", "kind": "block", "color": "#ff6b6b"},
    {"id": "h6", "progress": 0.71, "x": 0.50, "width": 0.18, "amp": 0.30, "speed": 1.4, "phase": 2.4, "label": "NEON SWEEPER", "kind": "sweeper", "color": "#55a7ff"},
    {"id": "h7a", "progress": 0.83, "x": 0.20, "width": 0.22, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "FINAL GATE", "kind": "beam", "color": "#52f6d2"},
    {"id": "h7b", "progress": 0.83, "x": 0.78, "width": 0.22, "amp": 0.0, "speed": 1.0, "phase": 0.0, "label": "FINAL GATE", "kind": "beam", "color": "#52f6d2"},
]


def hazard_x(hazard, elapsed):
    center = hazard["x"] + hazard["amp"] * math.sin(elapsed * hazard["speed"] + hazard["phase"])
    half = hazard["width"] / 2
    return max(half + 0.025, min(1 - half - 0.025, center))


def snapshot():
    with lock:
        now = time.time()
        start = room.get("race_started_at")
        elapsed = max(0.0, now - start) if start else 0.0
        return {
            "phase": room["phase"],
            "players": [
                {**{k: p[k] for k in ("id", "name", "color", "x", "progress", "finished", "rank", "hit_count", "last_hit", "combo", "tap_count")},
                 "stunned": now < p["slow_until"],
                 "drive_active": now < p["drive_until"],
                 "boosting": now < p["turbo_until"],
                 "turbo_ready": now >= p["turbo_ready_at"]}
                for p in room["players"].values()
            ],
            "winners": list(room["winners"]),
            "prize": room["prize"],
            "obstacles": [
                {**h, "current_x": hazard_x(h, elapsed)} for h in HAZARDS
            ],
            "elapsed": elapsed,
        }


def valid_room(code):
    return secrets.compare_digest(str(code or ""), ROOM_CODE)


def physics():
    while True:
        time.sleep(0.07)
        now = time.time()
        with lock:
            if room["phase"] != "race":
                continue
            start = room.get("race_started_at") or now
            elapsed = max(0.0, now - start)
            for p in room["players"].values():
                if p["finished"]:
                    continue
                fresh = now - p["touch"] < 0.45
                p["x"] = max(0.055, min(0.945, p["x"] + (p["steer"] * 0.020 if fresh else 0) + (0.5 - p["x"]) * 0.00035))

                # Students must tap FLIP to keep moving. No input means no forward progress.
                drive_active = now < p["drive_until"]
                turbo_active = now < p["turbo_until"]
                stunned = now < p["slow_until"]
                moving = drive_active or turbo_active

                # A player can hit each obstacle once, but only while actually moving through it.
                if moving:
                    for hazard in HAZARDS:
                        if hazard["id"] in p["hit_ids"]:
                            continue
                        if abs(p["progress"] - hazard["progress"]) <= 0.0075:
                            hx = hazard_x(hazard, elapsed)
                            if abs(p["x"] - hx) <= (hazard["width"] / 2 + 0.045):
                                p["hit_ids"].add(hazard["id"])
                                p["hit_count"] += 1
                                p["last_hit"] = hazard["label"]
                                p["slow_until"] = now + 1.15
                                p["drive_until"] = min(p["drive_until"], now + 0.12)
                                # Bounce sideways and slightly backward for a visible pinball-like penalty.
                                p["x"] = max(0.055, min(0.945, p["x"] + (0.12 if p["x"] <= hx else -0.12)))
                                p["progress"] = max(0.0, p["progress"] - 0.006)
                                p["combo"] = 0
                                break

                # Base motion is deliberately zero unless the student presses FLIP or TURBO.
                if moving:
                    base_speed = (0.0028 + min(p["combo"], 8) * 0.00018) if drive_active else 0.0
                    if turbo_active:
                        base_speed += 0.0048
                    if stunned:
                        base_speed *= 0.20
                    p["progress"] = min(1, p["progress"] + base_speed)
                if p["progress"] >= 1:
                    p["finished"] = True
                    p["rank"] = len(room["winners"]) + 1
                    room["winners"].append({"rank": p["rank"], "name": p["name"], "hits": p["hit_count"]})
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
.copy{background:#e8d7ae;color:#3d321c;margin-top:8px}.musicToggle{background:linear-gradient(120deg,#2d346d,#654aa1);color:#fff;width:100%;margin-top:10px}.note{font-size:13px;line-height:1.5;color:#665b43}

.winner-banner{display:none;margin:12px 0;padding:18px 14px;text-align:center;border:3px solid #f3cf68;border-radius:16px;background:radial-gradient(circle at top,#fff4bd,#f6d76f 48%,#dda83c);color:#59370a;box-shadow:0 0 0 4px #fff5d0,0 8px 24px #7a4b1e55;animation:winnerPulse 1.4s ease-in-out infinite alternate}
.winner-banner .winner-kicker{font-size:13px;font-weight:900;letter-spacing:2px}
.winner-banner .winner-name{font:bold clamp(25px,4vw,38px) Georgia;margin:6px 0;text-shadow:0 2px #fff8d8}
.winner-banner .winner-detail{font-weight:800;font-size:15px}
@keyframes winnerPulse{from{transform:scale(1);box-shadow:0 0 0 4px #fff5d0,0 8px 24px #7a4b1e55}to{transform:scale(1.012);box-shadow:0 0 0 5px #fff8df,0 10px 30px #ffda6b99}}
@media(max-width:850px){main{grid-template-columns:1fr}}
</style></head><body>
<header><div class="brand">JAMIE ENGLISH</div><h1>🎄 CHRISTMAS PARTY 🎄</h1>CHRISTMAS ORNAMENT RACE · PLAY TOGETHER!</header>
<section id="adminGate"><h2>TEACHER ACCESS</h2><p>선생님 PIN을 입력하면 학생용 QR 코드와 게임 관리 화면이 열립니다.</p><input id="pin" type="password" placeholder="선생님 PIN" autocomplete="current-password"><button id="connect">게임 관리 화면 열기</button><p id="gateMsg" class="note">PIN은 배포 설정에서 지정한 값입니다.</p></section>
<main id="adminArea"><section class="card"><h2>🏁 LIVE ORNAMENT RACE 🏁</h2><canvas id="board" width="900" height="1020"></canvas></section>
<aside class="card side"><h2>📱 SCAN TO JOIN</h2><p>학생들은 가운데 FLIP!을 리듬 있게 눌러 앞으로 가고, 좌우로 장애물을 피하며, TURBO를 타이밍에 맞춰 사용합니다. 가만히 있으면 전진하지 않습니다.</p>
<div class="qrrow"><div id="qr"></div><div><b>JOIN THE RACE!</b><div id="url"></div><div><b>ROOM:</b> <span id="roomCode"></span></div><button class="copy" id="copyLink">학생 링크 복사</button></div></div>
<div id="status">참가자를 기다리는 중</div><div id="winnerBanner" class="winner-banner" aria-live="polite"><div class="winner-kicker">JAMIE ENGLISH · RACE CHAMPION</div><div class="winner-name" id="winnerName"></div><div class="winner-detail" id="winnerDetail"></div></div><b>참가자 명단</b><div id="players">아직 참가자가 없습니다.</div>
<label>시상 인원 <input id="wc" type="number" min="1" max="10" value="3" style="width:75px"></label>
<label>경품 이름 <input id="prize" value="크리스마스 선물" style="width:100%"></label>
<button class="musicToggle" id="musicToggle" type="button">🎵 긴장감 음악: ON</button><p class="note" id="musicHint">경기 시작을 누르면 선생님 컴퓨터 스피커에서 긴장감 있는 오리지널 음악이 재생됩니다.</p><button class="start" id="start">🎄 레이스 시작!</button><button class="next" id="reset">다음 라운드 / 초기화</button>
<h3>🏆 결과</h3><div id="results"><div class="rank">아직 결과가 없습니다.</div></div><p><button id="copyResults">결과 복사</button></p>
<p class="note">학생은 FLIP! 버튼을 눌러야 전진합니다. 좌우로 레이저 게이트와 스위퍼를 피하고, TURBO는 5초마다 한 번씩 쓸 수 있습니다. 충돌하면 뒤로 튕기고 잠시 감속합니다. 학생 이름과 경기 결과는 현재 서버 메모리에만 임시 저장됩니다. 서버가 재시작되면 초기화됩니다. 게임을 진행하는 동안 이 선생님 화면을 열어두세요.</p></aside></main>
<script>
let state=null,teacherPin='',joinUrl='',roomCode='',pollTimer=null;
const c=document.getElementById('board'),g=c.getContext('2d');

// Original suspense arcade score created with Web Audio API (no music files or external track).
// Audio is played from the teacher's computer speakers so the whole class can hear it.
let musicEnabled=true,audioCtx=null,musicMaster=null,musicTimer=null,musicStep=0,lastPhase='lobby',lastHitCounts={};
const BPM=136, STEP_MS=60000/BPM/2;
function audioReady(){
 const AC=window.AudioContext||window.webkitAudioContext;
 if(!AC)return false;
 if(!audioCtx){audioCtx=new AC();musicMaster=audioCtx.createGain();musicMaster.gain.value=0;musicMaster.connect(audioCtx.destination);}
 if(audioCtx.state==='suspended')audioCtx.resume();
 return true;
}
function note(freq,when,duration,wave='triangle',volume=.045,cutoff=1800){
 if(!audioCtx||!musicMaster)return;
 const osc=audioCtx.createOscillator(),filter=audioCtx.createBiquadFilter(),gain=audioCtx.createGain();
 osc.type=wave;osc.frequency.setValueAtTime(freq,when);
 filter.type='lowpass';filter.frequency.setValueAtTime(cutoff,when);filter.Q.value=.7;
 gain.gain.setValueAtTime(.0001,when);gain.gain.linearRampToValueAtTime(volume,when+.018);gain.gain.exponentialRampToValueAtTime(.0001,when+duration);
 osc.connect(filter);filter.connect(gain);gain.connect(musicMaster);osc.start(when);osc.stop(when+duration+.04);
}
function kick(when){
 if(!audioCtx||!musicMaster)return;
 const osc=audioCtx.createOscillator(),gain=audioCtx.createGain();osc.type='sine';
 osc.frequency.setValueAtTime(115,when);osc.frequency.exponentialRampToValueAtTime(43,when+.16);
 gain.gain.setValueAtTime(.0001,when);gain.gain.linearRampToValueAtTime(.19,when+.008);gain.gain.exponentialRampToValueAtTime(.0001,when+.19);
 osc.connect(gain);gain.connect(musicMaster);osc.start(when);osc.stop(when+.21);
}
function tickNoise(when){
 if(!audioCtx||!musicMaster)return;
 const osc=audioCtx.createOscillator(),filter=audioCtx.createBiquadFilter(),gain=audioCtx.createGain();
 osc.type='square';osc.frequency.setValueAtTime(1550,when);filter.type='highpass';filter.frequency.value=1250;
 gain.gain.setValueAtTime(.0001,when);gain.gain.linearRampToValueAtTime(.025,when+.004);gain.gain.exponentialRampToValueAtTime(.0001,when+.055);
 osc.connect(filter);filter.connect(gain);gain.connect(musicMaster);osc.start(when);osc.stop(when+.07);
}
function musicTick(){
 if(!audioCtx||!musicMaster||!musicEnabled)return;
 const t=audioCtx.currentTime+.035,step=musicStep%32,bar=Math.floor(musicStep/32)%4;
 const roots=[73.42,58.27,65.41,69.30]; // D, Bb, C, A - minor suspense progression
 const root=roots[bar];
 const motif=[1,1.1892,1.4983,1.7818,1.4983,1.1892,1.0595,1.1892,
              1.3348,1.4983,1.7818,2,1.7818,1.4983,1.3348,1.1892];
 const f=root*2*motif[step%16];
 note(f,t,.17,'sawtooth',.027,1450);
 if(step%4===0){note(root,t,.31,'triangle',.13,210);kick(t);}
 if(step%2===1)tickNoise(t);
 if(step===15||step===31)note(root*4,t,.42,'sine',.035,3200);
 musicStep++;
}
async function startMusic(){
 if(!musicEnabled||!audioReady())return;
 try{await audioCtx.resume();}catch(e){return;}
 if(musicTimer)return;
 musicStep=0;const now=audioCtx.currentTime;
 musicMaster.gain.cancelScheduledValues(now);musicMaster.gain.setValueAtTime(Math.max(.0001,musicMaster.gain.value),now);musicMaster.gain.linearRampToValueAtTime(.62,now+.8);
 musicTick();musicTimer=setInterval(musicTick,STEP_MS);
}
function stopMusic(){
 if(musicTimer){clearInterval(musicTimer);musicTimer=null;}
 if(audioCtx&&musicMaster){const now=audioCtx.currentTime;musicMaster.gain.cancelScheduledValues(now);musicMaster.gain.setValueAtTime(Math.max(.0001,musicMaster.gain.value),now);musicMaster.gain.linearRampToValueAtTime(.0001,now+.65);}
}
function playHitCue(){
 if(!audioReady())return;const t=audioCtx.currentTime+.02;note(260,t,.12,'square',.11,900);note(150,t+.10,.18,'sawtooth',.09,700);
}
function playFinishCue(){
 if(!audioReady())return;const t=audioCtx.currentTime+.05;[587.33,739.99,880,1174.66].forEach((f,i)=>note(f,t+i*.13,.38,'triangle',.10,2600));
}
function roundRect(x,y,w,h,r){g.beginPath();g.roundRect(x,y,w,h,r);} 

function draw(){
 g.clearRect(0,0,900,1020);
 let bg=g.createLinearGradient(0,0,0,1020);bg.addColorStop(0,'#090b25');bg.addColorStop(.55,'#17113c');bg.addColorStop(1,'#080d27');g.fillStyle=bg;g.fillRect(0,0,900,1020);
 // Space grid and stars
 for(let i=0;i<85;i++){let x=(i*137+31)%900,y=(i*233+47)%1020;g.globalAlpha=.25+(i%4)*.12;g.fillStyle=i%3===0?'#67efff':i%3===1?'#c5a2ff':'#ffffff';g.beginPath();g.arc(x,y,(i%3)+1,0,Math.PI*2);g.fill()}g.globalAlpha=1;
 // Neon rails
 let rail=g.createLinearGradient(0,0,900,0);rail.addColorStop(0,'#1ef5cb');rail.addColorStop(.5,'#8dff7a');rail.addColorStop(1,'#1ef5cb');g.shadowColor='#36f4d5';g.shadowBlur=24;g.strokeStyle=rail;g.lineWidth=13;g.beginPath();g.moveTo(48,24);g.lineTo(48,996);g.moveTo(852,24);g.lineTo(852,996);g.stroke();g.shadowBlur=0;
 g.strokeStyle='#ffffff22';g.lineWidth=2;for(let y=110;y<950;y+=105){g.beginPath();g.moveTo(62,y);g.lineTo(838,y);g.stroke()}
 g.textAlign='center';g.fillStyle='#8ff8ee';g.font='bold 22px Arial';g.fillText('NEON DODGE COURSE  ·  AVOID THE OBSTACLES!',450,42);
 g.fillStyle='#d9faff';g.font='bold 25px Georgia';g.fillText('❄ START ❄',450,88);
 // Hazards are fixed in course space; moving ones slide left/right.
 if(state?.obstacles){state.obstacles.forEach(h=>{let x=65+h.current_x*770,y=120+h.progress*780,w=h.width*770;
   g.save();g.translate(x,y);g.shadowColor=h.color;g.shadowBlur=24;
   if(h.kind==='sweeper'){g.rotate(Math.sin((state.elapsed||0)*h.speed+h.phase)*.22);roundRect(-w/2,-10,w,20,10);g.fillStyle=h.color;g.fill();roundRect(-w/2,-4,w,8,4);g.fillStyle='#ffffff';g.fill();}
   else {roundRect(-w/2,-13,w,26,9);g.fillStyle=h.color;g.fill();roundRect(-w/2+5,-5,w-10,10,5);g.fillStyle='#fff5ff';g.fill();}
   g.shadowBlur=0;g.fillStyle='#fff';g.font='bold 12px Arial';g.textAlign='center';g.fillText(h.kind==='sweeper'?'SWEEP!':'DODGE!',0,-22);g.restore();
 })}
 g.fillStyle='#ffdc89';g.font='bold 24px Georgia';g.fillText('🏁 FINISH 🏁',450,972);
 // Player orbs with glow and name tags
 if(state)state.players.forEach(p=>{let xx=65+p.x*770,yy=120+p.progress*780;g.save();g.shadowColor=p.color;g.shadowBlur=25;g.beginPath();g.arc(xx,yy,23,0,Math.PI*2);g.fillStyle=p.color;g.fill();g.shadowBlur=0;g.strokeStyle='#ffffff';g.lineWidth=3;g.stroke();g.fillStyle='#ffffff';g.font='bold 12px Arial';g.textAlign='center';g.fillText(p.name.slice(0,8),xx,yy+4);if(p.stunned){g.strokeStyle='#ff536f';g.lineWidth=5;g.beginPath();g.arc(xx,yy,33,0,Math.PI*2);g.stroke()}g.restore()});
}
async function poll(){try{
 state=await(await fetch('/api/state?room='+encodeURIComponent(roomCode),{headers:{'X-Teacher-Pin':teacherPin}})).json();
 if(!state.players)throw Error('관리 인증이 만료됐어요. 새로고침 후 PIN을 다시 입력해 주세요.');
 state.players.forEach(p=>{const before=lastHitCounts[p.id]||0;if(p.hit_count>before&&state.phase==='race')playHitCue();lastHitCounts[p.id]=p.hit_count;});
 if(lastPhase==='race'&&state.phase==='finished'){stopMusic();playFinishCue();}
 if(state.phase==='lobby'&&lastPhase==='race')stopMusic();
 lastPhase=state.phase;
 document.getElementById('players').innerHTML=state.players.map(p=>`<div class="rank">${esc(p.name)}${p.finished?' 🏁 '+p.rank+'등':''} · 장애물 ${p.hit_count}회 · FLIP ${p.tap_count||0}회 · COMBO x${p.combo||0} ${p.stunned?'💥 충돌':p.boosting?'🚀 TURBO':''}</div>`).join('')||'아직 참가자가 없습니다.';
 document.getElementById('status').textContent=state.phase==='lobby'?`참가자 ${state.players.length}명 · 대기 중 · 장애물 코스`:state.phase==='race'?'장애물 피하며 레이스 진행 중!':'레이스 종료!';
 const champion=state.winners.find(w=>w.rank===1);
 const winnerBanner=document.getElementById('winnerBanner');
 if(champion){
   winnerBanner.style.display='block';
   document.getElementById('winnerName').textContent=champion.name+' 학생';
   document.getElementById('winnerDetail').textContent=state.phase==='finished'?'🎉 1등 우승! 축하합니다! 🎉':'🥇 현재 1등 · 다른 선수들의 결승을 기다리는 중';
 }else{winnerBanner.style.display='none';}
 const medals={1:'🥇',2:'🥈',3:'🥉'};
 document.getElementById('results').innerHTML=state.winners.slice(0,3).map(w=>`<div class="rank">${medals[w.rank]||'🏅'} <b>${w.rank}등 ${esc(w.name)}</b>${w.rank===1?' · 🏆 최종 우승':''} · 장애물 ${w.hits||0}회</div>`).join('')||'<div class="rank">아직 결과가 없습니다.</div>';
 draw();
 }catch(e){document.getElementById('status').textContent=e.message}}
function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
async function connect(){teacherPin=document.getElementById('pin').value;try{let r=await fetch('/api/info',{headers:{'X-Teacher-Pin':teacherPin}}),d=await r.json();if(!r.ok)throw Error(d.error||'PIN을 확인해 주세요.');joinUrl=d.join_url;roomCode=d.room_code;document.getElementById('url').textContent=joinUrl;document.getElementById('roomCode').textContent=roomCode;document.getElementById('qr').innerHTML='';if(window.QRCode)new QRCode(document.getElementById('qr'),{text:joinUrl,width:150,height:150});document.getElementById('adminGate').style.display='none';document.getElementById('adminArea').style.display='grid';poll();pollTimer=setInterval(poll,250)}catch(e){document.getElementById('gateMsg').textContent=e.message}}
document.getElementById('connect').onclick=connect;document.getElementById('pin').addEventListener('keydown',e=>{if(e.key==='Enter')connect()});
async function adminPost(path,data={}){let r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Teacher-Pin':teacherPin},body:JSON.stringify(data)}),d=await r.json();if(!r.ok)throw Error(d.error||'요청을 처리하지 못했어요.');return d}
document.getElementById('musicToggle').onclick=()=>{
 musicEnabled=!musicEnabled;
 document.getElementById('musicToggle').textContent=musicEnabled?'🎵 긴장감 음악: ON':'🔇 음악: OFF';
 document.getElementById('musicHint').textContent=musicEnabled?'경기 시작을 누르면 선생님 컴퓨터 스피커에서 음악이 재생됩니다.':'음악이 꺼져 있습니다. 다시 누르면 경기 음악을 사용할 수 있어요.';
 if(!musicEnabled)stopMusic();else if(state?.phase==='race')startMusic();
};
document.getElementById('start').onclick=async()=>{try{if(musicEnabled)startMusic();await adminPost('/api/start');lastPhase='race';poll()}catch(e){stopMusic();alert(e.message)}};
document.getElementById('reset').onclick=async()=>{try{stopMusic();lastHitCounts={};await adminPost('/api/reset',{winner_count:+document.getElementById('wc').value||3,prize:document.getElementById('prize').value});lastPhase='lobby';poll()}catch(e){alert(e.message)}};
document.getElementById('copyLink').onclick=()=>navigator.clipboard?.writeText(joinUrl).then(()=>alert('학생 링크를 복사했어요.')).catch(()=>alert(joinUrl));
document.getElementById('copyResults').onclick=()=>{let t=(state?.winners||[]).map(w=>`${w.rank}등 ${w.name}`).join('\n');navigator.clipboard?.writeText(t).then(()=>alert('결과를 복사했어요.')).catch(()=>alert(t))};
</script></body></html>'''

PLAYER = r'''<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"><title>Jamie Pinball Race Player</title>
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;text-align:center;padding:12px;background:radial-gradient(ellipse at top,#39245f 0,#11102d 58%,#05091d 100%);font-family:Arial,sans-serif;color:#fff4d8;touch-action:manipulation}
.card{max-width:500px;margin:auto;padding:16px;background:linear-gradient(160deg,#fff9ec,#f1e4c6);color:#173d36;border:3px solid #e4c46c;border-radius:23px;box-shadow:0 12px 34px #0008}
.brand{font:bold 22px Georgia;letter-spacing:2px;color:#0d5038}h1{font:bold 24px Georgia;margin:6px;color:#a51d32}h2{font-size:18px;margin:7px}
input{width:100%;padding:15px;border:2px solid #d8c38f;border-radius:12px;font-size:20px;text-align:center}
button{border:0;border-radius:16px;font-size:20px;font-weight:bold;padding:15px;touch-action:none;user-select:none;-webkit-user-select:none;cursor:pointer}
.join{width:100%;margin-top:12px;background:#0d5439;color:#fff1c7}
.gamehud{background:#101337;border:2px solid #7665cc;border-radius:15px;padding:10px;color:#eafcff;margin:10px 0}.gamehud strong{color:#ffe28a}
#miniTrack{width:100%;height:auto;display:block;border-radius:15px;border:2px solid #5be9df;background:#090d28;box-shadow:0 0 18px #35ddd366}
.track{height:15px;background:#d6d0bd;border-radius:20px;overflow:hidden;margin:10px 0}.bar{height:100%;width:0;background:linear-gradient(90deg,#16c99b,#e4c44b)}
.metrics{display:flex;justify-content:space-between;gap:8px;font-weight:bold;color:#26345d;font-size:14px}.metrics span{background:#fff;border-radius:10px;padding:7px 10px;flex:1}
.controls{display:grid;grid-template-columns:1fr 1.2fr 1fr;gap:8px;margin-top:12px;align-items:stretch}
.controls button{min-height:82px;background:linear-gradient(#f5d980,#c18b2c);color:#49320b;box-shadow:0 5px 0 #8c6421;padding:10px 4px;font-size:18px}
#flip{background:linear-gradient(145deg,#50f2d1,#08a98b);color:#063d38;box-shadow:0 5px 0 #087b70;font-size:19px}
#flip:active{transform:translateY(4px);box-shadow:none;filter:brightness(1.12)}
.controls button:active{transform:translateY(3px);box-shadow:none}
#boost{width:100%;height:64px;margin-top:12px;background:linear-gradient(#ef566d,#a7193e);color:white;box-shadow:0 5px 0 #67152d}
#boost:disabled{opacity:.48;filter:grayscale(.4)}#boost.cool{background:linear-gradient(#77778b,#45455a);box-shadow:0 5px 0 #29293f}
#msg{font-weight:bold;margin:10px 0;color:#0d5038;min-height:36px;line-height:1.35}
#finishBanner{display:none;margin:12px 0;padding:16px 10px;border:3px solid #e9c35c;border-radius:16px;background:linear-gradient(135deg,#fff3bd,#f3ce63);color:#59370a;box-shadow:0 5px 18px #b9852b55;animation:winnerPulse 1.2s ease-in-out infinite alternate}
#finishTitle{font:bold 27px Georgia;margin-bottom:5px}
#finishDetail{font-weight:800;font-size:15px}
@keyframes winnerPulse{from{transform:scale(1)}to{transform:scale(1.018)}}
#hitCount{font-weight:bold;color:#9c2635}small{color:#69715f;line-height:1.5;display:block;margin-top:10px}
.tip{background:#fff;border:1px dashed #c8a451;border-radius:12px;padding:9px;color:#514522;font-size:13px;line-height:1.55;margin-top:10px}
@media(max-width:360px){.controls button{font-size:16px}#flip{font-size:17px}}
</style></head><body><div class="card"><div class="brand">JAMIE ENGLISH</div><h1>🎄 CHRISTMAS PARTY 🎄</h1><h2>PINBALL DODGE RACE</h2>
<div id="join"><p>이름을 입력하고 핀볼 레이스에 참가하세요!</p><input id="name" maxlength="14" placeholder="내 이름" autocomplete="nickname"><button class="join" id="enter">🎁 레이스 참가하기</button></div>
<div id="game" hidden><h2 id="hello"></h2><div id="finishBanner" aria-live="assertive"><div id="finishTitle">🏆 1등 우승!</div><div id="finishDetail"></div></div><div class="gamehud"><div id="msg">선생님이 시작할 때까지 기다려 주세요.</div><div class="metrics"><span>💥 충돌 <strong id="hitCount">0</strong></span><span>🔥 콤보 <strong id="combo">0</strong></span><span>🏁 진행 <strong id="percent">0%</strong></span></div></div>
<canvas id="miniTrack" width="420" height="360"></canvas><div class="track"><div class="bar" id="bar"></div></div>
<div class="controls"><button id="left">⬅️<br>LEFT</button><button id="flip">👆 FLIP!<br><small style="color:#064c43;margin:2px 0 0">계속 눌러 전진!</small></button><button id="right">RIGHT<br>➡️</button></div>
<button id="boost" disabled>⚡ TURBO! (한 번에 강하게!)</button>
<div class="tip">🎯 <b>게임 방법</b><br>① 가운데 <b>FLIP!</b>을 리듬 있게 계속 눌러야 앞으로 가요.<br>② 왼쪽·오른쪽으로 장애물을 피하세요.<br>③ 위험한 구간에서는 <b>TURBO</b>를 사용하세요.<br>가만히 있으면 공도 멈춰요!</div></div></div>
<script>
const roomCode=new URLSearchParams(location.search).get('room')||'';
let pid=null,playerToken='',steer=0,lastState=null,sendBusy=false,sendAgain=false,turboTimer=null,lastTurboReady=true;
const mini=document.getElementById('miniTrack'),mg=mini.getContext('2d'),boostButton=document.getElementById('boost'),flipButton=document.getElementById('flip');
async function post(url,data){let r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,room:roomCode})}),d=await r.json();if(!r.ok)throw Error(d.error||'오류');return d}
document.getElementById('enter').onclick=async()=>{try{if(!roomCode)throw Error('선생님이 보내준 참가 링크로 다시 접속해 주세요.');let d=await post('/api/join',{name:document.getElementById('name').value});pid=d.id;playerToken=d.token;document.getElementById('join').hidden=true;document.getElementById('game').hidden=false;document.getElementById('hello').textContent='🎄 '+d.name+' 선수, 준비!';poll();requestAnimationFrame(renderLoop)}catch(e){alert(e.message)}};
function bindDirection(id,direction){const el=document.getElementById(id);el.addEventListener('pointerdown',e=>{e.preventDefault();try{el.setPointerCapture(e.pointerId)}catch(_){}steer=direction;send()});const release=e=>{e.preventDefault();steer=0;send()};['pointerup','pointercancel','lostpointercapture'].forEach(v=>el.addEventListener(v,release));}
async function send(){if(!pid)return;if(sendBusy){sendAgain=true;return}sendBusy=true;try{await post('/api/control',{id:pid,token:playerToken,steer})}catch(e){}finally{sendBusy=false;if(sendAgain){sendAgain=false;send()}}}
async function flip(){if(!pid||lastState?.phase!=='race')return;const p=lastState.players?.find(v=>v.id===pid);if(!p||p.finished)return;flipButton.animate([{transform:'scale(1)'},{transform:'scale(.94)'},{transform:'scale(1)'}],{duration:130});try{await post('/api/control',{id:pid,token:playerToken,steer,pulse:true})}catch(e){document.getElementById('msg').textContent='연결이 잠시 끊겼어요. 다시 눌러주세요.'}}
flipButton.addEventListener('pointerdown',e=>{e.preventDefault();flip()});
async function turbo(){if(!pid||lastState?.phase!=='race')return;const p=lastState.players?.find(v=>v.id===pid);if(!p||p.finished||!p.turbo_ready)return;boostButton.disabled=true;boostButton.classList.add('cool');boostButton.textContent='🚀 TURBO 충전 중...';try{await post('/api/control',{id:pid,token:playerToken,steer,turbo:true})}catch(e){} }
boostButton.addEventListener('click',turbo);
bindDirection('left',-1);bindDirection('right',1);
setInterval(()=>{if(pid&&steer!==0)send()},150);
window.addEventListener('blur',()=>{steer=0;send()});document.addEventListener('visibilitychange',()=>{if(document.hidden){steer=0;send()}});
function roundRect(ctx,x,y,w,h,r){ctx.beginPath();ctx.roundRect(x,y,w,h,r)}
function drawMini(p,s){const w=420,h=360,now=performance.now();mg.clearRect(0,0,w,h);let bg=mg.createLinearGradient(0,0,0,h);bg.addColorStop(0,'#11143b');bg.addColorStop(1,'#080b24');mg.fillStyle=bg;mg.fillRect(0,0,w,h);
for(let i=0;i<36;i++){mg.fillStyle=i%3?'#6deaff88':'#ffffff66';mg.beginPath();mg.arc((i*83+21)%w,(i*53+17)%h,1.5,0,Math.PI*2);mg.fill()}
mg.strokeStyle='#38e6cf';mg.lineWidth=5;mg.shadowColor='#38e6cf';mg.shadowBlur=12;mg.beginPath();mg.moveTo(15,0);mg.lineTo(15,h);mg.moveTo(w-15,0);mg.lineTo(w-15,h);mg.stroke();mg.shadowBlur=0;
const running=s.phase==='race'&&!p.finished&&p.drive_active,scroll=running?(p.progress*1100+now*.055)%72:0;mg.strokeStyle='#ffffff55';mg.lineWidth=3;mg.setLineDash([22,24]);for(let x of [148,272]){mg.beginPath();mg.moveTo(x,-72+scroll);mg.lineTo(x,h+72);mg.stroke()}mg.setLineDash([]);
// Approaching moving obstacles: the player sees the gap before reaching it.
(s.obstacles||[]).forEach(o=>{let ahead=o.progress-p.progress;if(ahead<-.018||ahead>.34)return;let y=30+((.34-ahead)/.34)*250,x=24+o.current_x*372,ww=o.width*372;mg.save();mg.translate(x,y);mg.shadowColor=o.color;mg.shadowBlur=18;if(o.kind==='sweeper'){mg.rotate(Math.sin((s.elapsed||0)*o.speed+o.phase)*.2)}mg.fillStyle=o.color;roundRect(mg,-ww/2,-9,ww,18,8);mg.fill();mg.fillStyle='#fff';roundRect(mg,-ww/2+4,-3,ww-8,6,3);mg.fill();mg.restore()});
// Pegs and pinball bumpers enrich the track.
for(let row=0;row<5;row++){for(let col=0;col<6;col++){let x=50+col*64+(row%2)*28,y=58+row*48+((p.progress*140)%48);mg.beginPath();mg.arc(x,y,4,0,Math.PI*2);mg.fillStyle='#f5ca64';mg.shadowColor='#f5ca64';mg.shadowBlur=8;mg.fill();mg.shadowBlur=0}}
const px=24+p.x*372,py=304+(running?Math.sin(now/55)*4:0);if(p.boosting){mg.save();mg.strokeStyle='#ffdf70';mg.lineWidth=5;for(let i=0;i<5;i++){mg.beginPath();mg.moveTo(px-20-i*5,py+5+i*4);mg.lineTo(px-42-i*7,py+5+i*4);mg.stroke()}mg.restore()}
mg.save();mg.shadowColor=p.color;mg.shadowBlur=24;mg.fillStyle=p.color;mg.beginPath();mg.arc(px,py,17,0,Math.PI*2);mg.fill();mg.strokeStyle='#fff';mg.lineWidth=3;mg.stroke();mg.restore();mg.fillStyle='#fff0b7';mg.font='bold 13px Arial';mg.textAlign='center';mg.fillText('YOU',px,py-25);
mg.fillStyle=running?'#7dffb2':'#ffe28a';mg.font='bold 13px Arial';mg.fillText(running?'FLIP POWER!':'TAP FLIP TO MOVE',w/2,h-12);
}
function renderLoop(){if(pid&&lastState){const p=lastState.players?.find(v=>v.id===pid);if(p)drawMini(p,lastState)}requestAnimationFrame(renderLoop)}
async function poll(){if(!pid)return;try{let r=await fetch('/api/state?room='+encodeURIComponent(roomCode)),s=await r.json(),p=s.players?.find(v=>v.id===pid);if(!r.ok||!p){document.getElementById('msg').textContent=s.error||'참가 정보가 초기화됐어요. 선생님께 다시 참가 링크를 받아 주세요.';boostButton.disabled=true;return}lastState=s;let pct=Math.round(p.progress*100);document.getElementById('bar').style.width=pct+'%';document.getElementById('percent').textContent=pct+'%';document.getElementById('hitCount').textContent=p.hit_count+'회';document.getElementById('combo').textContent='x'+(p.combo||0);boostButton.disabled=s.phase!=='race'||p.finished||!p.turbo_ready;boostButton.classList.toggle('cool',!p.turbo_ready);boostButton.textContent=p.turbo_ready?'⚡ TURBO! (타이밍 공격)':'🚀 TURBO 충전 중';
if(p.finished){const medal=p.rank===1?'🥇':p.rank===2?'🥈':p.rank===3?'🥉':'🏁';const title=p.rank===1?'🏆 1등 우승!':`${medal} ${p.rank}등 도착!`;document.getElementById('finishBanner').style.display='block';document.getElementById('finishTitle').textContent=title;document.getElementById('finishDetail').textContent=p.rank===1?'축하해요! 가장 먼저 결승선을 통과했어요!':`축하해요! ${p.rank}등으로 결승선을 통과했어요!`;document.getElementById('msg').textContent=title+' 축하합니다!';}else{document.getElementById('finishBanner').style.display='none';if(p.stunned)document.getElementById('msg').textContent='💥 '+p.last_hit+' 충돌! 공이 튕겼어요. 다시 FLIP!';else if(s.phase==='lobby')document.getElementById('msg').textContent='선생님이 시작할 때까지 기다려 주세요!';else if(s.phase==='race')document.getElementById('msg').textContent=p.drive_active?'🔥 계속 FLIP! 좌우로 피하고 콤보를 이어가요!':'👆 멈춰 있어요! 가운데 FLIP!을 눌러야 앞으로 가요!';else document.getElementById('msg').textContent='레이스가 끝났어요!';}
}catch(e){document.getElementById('msg').textContent='연결이 잠시 끊겼어요. 다시 연결 중입니다.'}setTimeout(poll,220)}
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
                    "hit_count": 0, "last_hit": "", "slow_until": 0.0, "hit_ids": set(),
                    "drive_until": 0.0, "last_tap": 0.0, "combo": 0, "tap_count": 0,
                    "turbo_until": 0.0, "turbo_ready_at": 0.0,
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
                now = time.time()
                player["touch"] = now
                if data.get("pulse"):
                    interval = now - player["last_tap"] if player["last_tap"] else 0
                    if 0.20 <= interval <= 0.75:
                        player["combo"] = min(12, player["combo"] + 1)
                    else:
                        player["combo"] = 1
                    player["last_tap"] = now
                    player["tap_count"] += 1
                    # Each press powers the ball for a short window. No tapping = no forward motion.
                    player["drive_until"] = max(player["drive_until"], now + 0.38)
                if data.get("turbo") and now >= player["turbo_ready_at"]:
                    player["turbo_until"] = now + 1.35
                    player["turbo_ready_at"] = now + 5.0
                    player["drive_until"] = max(player["drive_until"], now + 1.35)
                    player["combo"] = max(player["combo"], 3)
                player["boost"] = False
            return self.send_json({"ok": True})

        if path == "/api/start":
            with lock:
                if not room["players"]:
                    return self.send_json({"error": "먼저 QR로 학생이 참가해야 해요."}, 400)
                room["phase"] = "race"
                room["winners"] = []
                room["race_started_at"] = time.time()
                for player in room["players"].values():
                    player.update({"x": 0.5, "progress": 0.0, "finished": False, "rank": None,
                                   "steer": 0, "boost": False, "touch": time.time(),
                                   "hit_count": 0, "last_hit": "", "slow_until": 0.0, "hit_ids": set(),
                                   "drive_until": 0.0, "last_tap": 0.0, "combo": 0, "tap_count": 0,
                                   "turbo_until": 0.0, "turbo_ready_at": 0.0})
            return self.send_json({"ok": True})

        if path == "/api/reset":
            with lock:
                room["phase"] = "lobby"
                room["players"] = {}
                room["winners"] = []
                room["race_started_at"] = None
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
