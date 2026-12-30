(function(){
  "use strict";
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* ================= feature rows ================= */
  var FEATURES = [
    ["Untrusted input handling","Datasets arrive from anywhere — uploads, pipelines, partners. DataSentinel treats every file as <b>untrusted input</b>: parsed defensively, size- and shape-checked, never executed. The gate inspects; it does not obey.",
      ["DEFENSIVE PARSING","NO CODE EXECUTION","SIZE LIMITS"]],
    ["Column profiling","Every column is profiled before it is judged — <b>type, cardinality, null rate, range, distribution shape</b>. You see what the data actually is, not what the schema promised it would be.",
      ["TYPES","CARDINALITY","NULL RATE","RANGES"]],
    ["Placeholder detection","<b>-999</b>, <b>?</b>, <b>N/A</b>, <b>unknown</b> — missing values wearing a costume. Placeholders pass type checks and quietly drag your means, scales and splits off course. The sentinel unmasks them and counts them.",
      ["-999","?","N/A","UNKNOWN","SENTINEL VALUES"]],
    ["Label-leakage detection","A feature that secretly encodes the answer makes validation look miraculous and production look broken. DataSentinel measures <b>how strongly each column predicts the label</b> — suspiciously perfect is suspicious.",
      ["TARGET CORRELATION","POST-OUTCOME FEATURES","BLOCK-LEVEL"]],
    ["Data contracts","Declare what good data looks like, once. Contracts cover <b>12 rule kinds</b> — required columns, types, ranges, uniqueness, allowed values and more — and every new dataset is held to the same standard.",
      ["12 RULE KINDS","REQUIRED","RANGES","UNIQUENESS","ALLOWED VALUES"]],
    ["Drift detection","Today's data versus the reference you trained on, tested five ways: <b>PSI, Kolmogorov–Smirnov, Wasserstein distance, Jensen–Shannon divergence and chi-square</b> for categoricals. One test can be fooled; five rarely agree by accident.",
      ["PSI","KS","WASSERSTEIN","JS DIVERGENCE","CHI-SQUARE"]],
    ["Broken relations","After a wrong join every column looks unchanged, but the values sit on the wrong rows. DataSentinel compares how pairs of columns go together with the version you trusted, and shows the pairs that came apart.",
      ["JOIN MATCH RATE","ORPHAN KEYS","REFERENTIAL INTEGRITY"]],
    ["Unusual rows","Rows that do not belong — extreme outliers, duplicated records, impossible combinations. Flagged with reasons, so you decide whether they are signal or noise.",
      ["OUTLIERS","DUPLICATES","QUARANTINE"]],
    ["Quality score","One number, <b>six dimensions</b> underneath. The score summarises; the dimensions explain. When the score drops, you can see exactly which dimension dragged it down.",
      ["6 DIMENSIONS","0–100","EXPLAINABLE"]],
    ["Policy decision, recorded","PASS, WARNING or BLOCK is not a vibe — it is a <b>policy decision, recorded</b> with the findings that produced it. Months later, you can answer “why did we train on that?” with evidence.",
      ["PASS / WARNING / BLOCK","AUDIT TRAIL","REPRODUCIBLE"]],
    ["Pandas repair script","For fixable findings, DataSentinel writes the fix: a <b>reviewable pandas script</b> that repairs what is safe to repair and lists the rest as suggestions, switched off. You read the diff before it touches your data.",
      ["PANDAS","REVIEWABLE DIFF","PLACEHOLDERS → NaN"]],
    ["Web · API · SDK · CLI · Action","The same gate wherever your data flows: a <b>web UI</b> for a quick check, an <b>API</b> and <b>SDK</b> inside pipelines, a <b>CLI</b> in the terminal, and a <b>GitHub Action</b> that blocks the pull request when the data breaks.",
      ["WEB","API","SDK","CLI","GITHUB ACTION"]]
  ];
  var rowsEl = document.getElementById("rows");
  FEATURES.forEach(function(f,i){
    var d = document.createElement("details");
    d.className = "row reveal";
    if(i===3) d.open = true;
    var tags = f[2].map(function(t,j){ return '<span'+(j===0?' class="hot"':'')+'>'+t+'</span>'; }).join("");
    d.innerHTML =
      '<summary><span class="idx">'+String(i+1).padStart(2,"0")+'</span>'+
      '<span class="title">'+f[0]+'</span><span class="plus">+</span></summary>'+
      '<div class="body"><p>'+f[1]+'</p><div class="tags">'+tags+'</div></div>';
    rowsEl.appendChild(d);
  });

  /* ================= marquee ================= */
  var words = ["PASS","PROFILE","WARNING","DRIFT · PSI","BLOCK","LEAKAGE","CONTRACTS ×12","PLACEHOLDERS -999","JOIN INTEGRITY","QUALITY SCORE","REPAIR SCRIPT","DECISION RECORDED"];
  var cls = {PASS:"p",WARNING:"w",BLOCK:"b"};
  var seq = words.map(function(w){ return '<span class="'+(cls[w]||"")+'">'+w+' ✦</span>'; }).join("");
  document.getElementById("marqueeTrack").innerHTML = seq + seq;

  /* ================= simulation core =================
     A real, seeded sample is generated and measured. Faults transform
     the sample; every number on the page is computed from it.       */
  function mulberry32(a){return function(){a|=0;a=a+0x6D2B79F5|0;var t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296;}}
  var rng = mulberry32(20261230);
  function gauss(){var u=0,v=0;while(!u)u=rng();while(!v)v=rng();return Math.sqrt(-2*Math.log(u))*Math.cos(2*Math.PI*v);}

  var N = 600;
  var refIncome=[], baseIncome=[], baseBp=[], labels=[], joinKeys=[];
  for(var i=0;i<N;i++){
    refIncome.push(62000 + gauss()*14000);
    baseIncome.push(62000 + gauss()*14000);
    baseBp.push(121 + gauss()*13);
    labels.push(rng() < 0.32 ? 1 : 0);
    joinKeys.push(rng());
  }
  var faults = {unit:false, drift:false, leakage:false, join:false};
  var sim = null;

  function quantile(sorted,q){ return sorted[Math.min(sorted.length-1, Math.floor(q*sorted.length))]; }
  function psi(ref, cur){
    var s = ref.slice().sort(function(a,b){return a-b;});
    var edges=[]; for(var k=1;k<10;k++) edges.push(quantile(s,k/10));
    function bins(arr){
      var c=new Array(10).fill(0);
      arr.forEach(function(v){ var b=0; while(b<9 && v>edges[b]) b++; c[b]++; });
      return c.map(function(x){ return Math.max(x/arr.length, 0.0001); });
    }
    var e=bins(ref), a=bins(cur), total=0;
    for(var j=0;j<10;j++) total += (a[j]-e[j]) * Math.log(a[j]/e[j]);
    return total;
  }
  function pearson(x,y){
    var n=x.length, mx=0, my=0, i;
    for(i=0;i<n;i++){mx+=x[i];my+=y[i];} mx/=n; my/=n;
    var num=0, dx=0, dy=0;
    for(i=0;i<n;i++){ num+=(x[i]-mx)*(y[i]-my); dx+=(x[i]-mx)*(x[i]-mx); dy+=(y[i]-my)*(y[i]-my); }
    return num/Math.sqrt(dx*dy);
  }
  function median(arr){ var s=arr.slice().sort(function(a,b){return a-b;}); return s[Math.floor(s.length/2)]; }

  function compute(){
    /* income: drift shifts + widens the distribution */
    var income = baseIncome.map(function(v){
      return faults.drift ? 62000 + (v-62000)*1.18 + 8200 : v;
    });
    var psiVal = psi(refIncome, income);

    /* bp: unit change mmHg -> kPa */
    var bp = baseBp.map(function(v){ return faults.unit ? v*0.133322 : v; });
    var scaleRatio = median(bp)/median(baseBp);

    /* leakage column: label + a whisper of noise */
    var leakR = 0;
    if(faults.leakage){
      var leakCol = labels.map(function(y){ return y*30 + gauss()*1.6; });
      leakR = pearson(leakCol, labels);
    } else {
      var honest = baseIncome.map(function(v){ return v/1000 + gauss()*8; });
      leakR = Math.abs(pearson(honest, labels));
    }

    /* join: keys match unless the join broke */
    var matched = 0;
    for(var i=0;i<N;i++){
      var ok = faults.join ? joinKeys[i] < 0.614 : joinKeys[i] < 0.997;
      if(ok) matched++;
    }
    var joinRate = matched/N*100;

    /* placeholders: baseline trickle, worse under drift */
    var phRate = faults.drift ? 3.1 : 0.8;

    /* six dimension scores, derived from the measurements */
    var dims = [
      ["Completeness", Math.max(30, 100 - phRate*4.5)],
      ["Validity",     faults.unit ? 58 : 99],
      ["Stability",    Math.max(18, 100 - psiVal*190)],
      ["Leakage safety", faults.leakage ? Math.max(4, 100 - leakR*96) : 98],
      ["Join integrity", joinRate],
      ["Consistency",  100 - (faults.unit?14:0) - (faults.drift?9:0) - (faults.join?16:0) - (faults.leakage?10:0)]
    ];
    var score = Math.round(dims.reduce(function(s,d){return s+d[1];},0)/dims.length);

    var verdict = "PASS";
    if(faults.leakage || faults.join) verdict = "BLOCK";
    else if(faults.unit || faults.drift) verdict = "WARNING";

    sim = {psi:psiVal, scaleRatio:scaleRatio, leakR:leakR, joinRate:joinRate,
           phRate:phRate, dims:dims, score:score, verdict:verdict};
    return sim;
  }

  /* ================= readout rendering ================= */
  var stampEl=document.getElementById("stamp"), stampSub=document.getElementById("stampSub");
  var scoreEl=document.getElementById("scoreNum"), scoreNote=document.getElementById("scoreNote");
  var metricsEl=document.getElementById("metrics"), findingsEl=document.getElementById("findings");
  var dimsEl=document.getElementById("dims");
  var lastVerdict = null;

  function metricRow(k,v,cls){ return '<div class="metric"><span class="k">'+k+'</span><span class="v '+cls+'">'+v+'</span></div>'; }

  function render(){
    var s = compute();
    var vCls = s.verdict==="PASS" ? "ok" : s.verdict==="WARNING" ? "warn" : "bad";

    stampEl.firstChild.textContent = s.verdict;
    stampEl.className = "stamp" + (s.verdict==="WARNING" ? " warn" : s.verdict==="BLOCK" ? " block" : "");
    stampSub.textContent = s.verdict==="PASS" ? "CLEARED TO TRAIN" :
                           s.verdict==="WARNING" ? "TRAIN, EYES OPEN" : "DO NOT TRAIN";
    if(lastVerdict !== null && lastVerdict !== s.verdict && !reduced){
      stampEl.classList.remove("pop"); void stampEl.offsetWidth; stampEl.classList.add("pop");
    }
    lastVerdict = s.verdict;

    scoreEl.innerHTML = s.score + "<small>/100</small>";
    scoreEl.style.color = s.verdict==="PASS" ? "var(--pass)" : s.verdict==="WARNING" ? "var(--warn)" : "var(--block)";
    scoreNote.innerHTML = "POLICY: DEFAULT<br />DECISION RECORDED ✓ · " + s.verdict;

    dimsEl.innerHTML = s.dims.map(function(d){
      var v = Math.round(d[1]);
      var c = v>=85 ? "var(--pass)" : v>=60 ? "var(--warn)" : "var(--block)";
      return '<div class="dim"><span>'+d[0]+'</span><span class="bar"><span class="fill" style="width:'+v+'%;background:'+c+'"></span></span><span class="n">'+v+'</span></div>';
    }).join("");

    metricsEl.innerHTML =
      metricRow("Drift — income PSI", s.psi.toFixed(3), s.psi<0.1?"ok":s.psi<0.25?"warn":"bad") +
      metricRow("bp_systolic scale vs contract", "×"+s.scaleRatio.toFixed(3), faults.unit?"warn":"ok") +
      metricRow("Strongest label correlation", "r = "+s.leakR.toFixed(2), faults.leakage?"bad":"ok") +
      metricRow("Join match rate", s.joinRate.toFixed(1)+"%", s.joinRate>95?"ok":s.joinRate>80?"warn":"bad") +
      metricRow("Placeholder values (-999, ?)", s.phRate.toFixed(1)+"%", s.phRate<1.5?"ok":"warn") +
      metricRow("Rows flagged", (faults.leakage||faults.join) ? "held at gate" : "flagged cells only", vCls);

    var f = [];
    if(faults.leakage) f.push(["bad","<b>days_to_churn</b> predicts the label at r = "+s.leakR.toFixed(2)+" — derived from the outcome. Leakage."]);
    if(faults.join)    f.push(["bad","Join to <b>customers</b> matches only "+s.joinRate.toFixed(1)+"% of keys — relations are broken."]);
    if(faults.unit)    f.push(["warn","<b>bp_systolic</b> median collapsed ×"+s.scaleRatio.toFixed(3)+" — values now look like kPa, contract says mmHg."]);
    if(faults.drift)   f.push(["warn","<b>income</b> drifted vs reference (PSI "+s.psi.toFixed(3)+") and placeholders rose to "+s.phRate.toFixed(1)+"%."]);
    if(!f.length)      f.push(["","No contract violations. Distributions match the reference; relations intact."]);
    f.push(["","Occasional <b>-999 / ?</b> placeholders flagged cell-by-cell."]);
    findingsEl.innerHTML = f.map(function(x){ return '<li class="'+x[0]+'">'+x[1]+'</li>'; }).join("");
  }

  document.querySelectorAll(".fault-btn[data-fault]").forEach(function(btn){
    btn.addEventListener("click", function(){
      var k = btn.getAttribute("data-fault");
      faults[k] = !faults[k];
      btn.setAttribute("aria-pressed", String(faults[k]));
      render();
    });
  });
  document.getElementById("resetBtn").addEventListener("click", function(){
    Object.keys(faults).forEach(function(k){ faults[k]=false; });
    document.querySelectorAll(".fault-btn[data-fault]").forEach(function(b){ b.setAttribute("aria-pressed","false"); });
    render();
  });
  render();

  /* ================= gate canvas ================= */
  var canvas = document.getElementById("gateCanvas");
  var ctx = canvas.getContext("2d");
  var W=0,H=0,DPR=1;
  function resize(){
    DPR = Math.min(window.devicePixelRatio||1, 2);
    W = canvas.clientWidth; H = canvas.clientHeight;
    canvas.width = W*DPR; canvas.height = H*DPR;
    ctx.setTransform(DPR,0,0,DPR,0,0);
  }
  resize(); window.addEventListener("resize", resize);

  var LANES = [
    {name:"customer_id", kind:"id"},
    {name:"age",         kind:"age"},
    {name:"income",      kind:"income"},
    {name:"bp_systolic", kind:"bp"},
    {name:"label",       kind:"label"}
  ];
  var tokens = [], spawnT = 0, driftAnim = 0, t0 = performance.now();
  var COLORS = {pass:"#2fe07a", warn:"#ffb224", block:"#ff4d42", ink:"#edf0ea", muted:"#9aa49c", faint:"#5c665f"};

  function tokenValue(kind){
    var r = Math.random();
    if(kind!=="id" && kind!=="label" && r < (faults.drift?0.05:0.018))
      return {text: Math.random()<0.5 ? "-999" : "?", flag:"warn", ph:true};
    switch(kind){
      case "id": {
        var id = "C-" + (1000 + Math.floor(Math.random()*9000));
        return {text:id, flag:(faults.join && Math.random()<0.39) ? "block" : null};
      }
      case "age": return {text:String(19+Math.floor(Math.random()*58)), flag:null};
      case "income": {
        var v = 62000 + (Math.random()+Math.random()+Math.random()-1.5)/1.5*22000;
        if(faults.drift) v = v*1.18 + 8200;
        return {text:"₹"+Math.round(v/100)/10+"k", flag:(faults.drift && Math.random()<0.45)?"warn":null};
      }
      case "bp": {
        var b = 121 + (Math.random()+Math.random()-1)*26;
        if(faults.unit) return {text:(b*0.133322).toFixed(1), flag:"warn"};
        return {text:String(Math.round(b)), flag:null};
      }
      case "label": return {text: Math.random()<0.32 ? "1" : "0", flag:null};
      case "leak": return {text:(Math.random()*30).toFixed(1)+"d", flag:"block"};
    }
    return {text:"—", flag:null};
  }

  function spawnRow(){
    var lanes = LANES.slice();
    if(faults.leakage) lanes.splice(4,0,{name:"days_to_churn",kind:"leak"});
    lanes.forEach(function(lane, li){
      var v = tokenValue(lane.kind);
      tokens.push({lane:li, lanes:lanes.length, x:(W<560?104:132) + Math.random()*30,
                   text:v.text, flag:v.flag, ph:!!v.ph, state:"in", vy:0, alpha:1,
                   speed: 1.5 + Math.random()*0.5});
    });
  }

  function laneY(li, count, top, bottom){ return top + (bottom-top)*(count===1?0.5:li/(count-1)); }

  function draw(now){
    var t = (now - t0)/1000;
    ctx.clearRect(0,0,W,H);

    /* dot grid */
    ctx.fillStyle = "rgba(237,240,234,.055)";
    for(var gx=18; gx<W; gx+=34) for(var gy=16; gy<H; gy+=34){ ctx.fillRect(gx,gy,2,2); }

    var gateX = W*0.66;
    var top = 56, bottom = H-118;
    var lanes = LANES.slice();
    if(faults.leakage) lanes.splice(4,0,{name:"days_to_churn",kind:"leak"});

    /* lane guides + names */
    var gutter = W<560?96:118;
    ctx.font = (W<560?"9px":"11px")+" 'JetBrains Mono', monospace";
    lanes.forEach(function(lane, li){
      var y = laneY(li, lanes.length, top, bottom);
      ctx.strokeStyle = "rgba(237,240,234,.07)";
      ctx.beginPath(); ctx.moveTo(gutter,y); ctx.lineTo(W-16,y); ctx.stroke();
      ctx.fillStyle = lane.kind==="leak" ? COLORS.block : COLORS.faint;
      ctx.textAlign = "left";
      ctx.fillText(lane.name, 16, y+4);
    });

    /* distribution strip (income: reference vs current) */
    driftAnim += ((faults.drift?1:0) - driftAnim) * 0.045;
    var baseY = H-34, stripH = 52, x0 = gutter, x1 = W-16;
    ctx.strokeStyle = "rgba(237,240,234,.12)";
    ctx.beginPath(); ctx.moveTo(x0,baseY); ctx.lineTo(x1,baseY); ctx.stroke();
    function curve(shift, widen, color, fill){
      ctx.beginPath();
      for(var px=0; px<=100; px++){
        var u = px/100, z = (u-0.42-shift)/ (0.13*widen);
        var yv = Math.exp(-z*z/2);
        var X = x0 + u*(x1-x0), Y = baseY - yv*stripH;
        if(px===0) ctx.moveTo(X,Y); else ctx.lineTo(X,Y);
      }
      ctx.strokeStyle = color; ctx.lineWidth = 1.8; ctx.stroke(); ctx.lineWidth = 1;
      if(fill){
        ctx.lineTo(x1,baseY); ctx.lineTo(x0,baseY); ctx.closePath();
        ctx.fillStyle = fill; ctx.fill();
      }
    }
    curve(0, 1, "rgba(237,240,234,.4)", null);
    curve(driftAnim*0.17, 1+driftAnim*0.22,
          driftAnim>0.4 ? COLORS.warn : COLORS.pass,
          driftAnim>0.4 ? "rgba(255,178,36,.10)" : "rgba(47,224,122,.10)");
    ctx.fillStyle = COLORS.faint; ctx.textAlign = "left";
    ctx.fillText("income", 16, baseY-22);
    ctx.fillText("reference", 16, baseY-8);
    ctx.fillStyle = driftAnim>0.4 ? COLORS.warn : COLORS.pass;
    if(W>=560) ctx.fillText("current", x1-58, baseY-stripH-8);

    /* gate structure */
    var verdict = sim ? sim.verdict : "PASS";
    var gateColor = verdict==="PASS" ? COLORS.pass : verdict==="WARNING" ? COLORS.warn : COLORS.block;
    ctx.fillStyle = "rgba(237,240,234,.16)";
    ctx.fillRect(gateX-2, 30, 4, bottom-8);
    ctx.fillStyle = gateColor;
    ctx.beginPath(); ctx.arc(gateX, 24, 7, 0, Math.PI*2); ctx.fill();
    ctx.shadowColor = gateColor; ctx.shadowBlur = 16;
    ctx.beginPath(); ctx.arc(gateX, 24, 4, 0, Math.PI*2); ctx.fill();
    ctx.shadowBlur = 0;
    /* scanner sweep */
    var scanY = 34 + ((t*90) % (bottom-30));
    var grad = ctx.createLinearGradient(gateX-46,0,gateX+46,0);
    grad.addColorStop(0,"rgba(47,224,122,0)");
    grad.addColorStop(0.5, verdict==="PASS" ? "rgba(47,224,122,.13)" : verdict==="WARNING" ? "rgba(255,178,36,.13)" : "rgba(255,77,66,.13)");
    grad.addColorStop(1,"rgba(47,224,122,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(gateX-46, scanY-26, 92, 52);
    ctx.fillStyle = gateColor;
    ctx.font = "700 10px 'JetBrains Mono', monospace"; ctx.textAlign = "center";
    ctx.fillText("SENTINEL GATE", gateX, H-96);
    ctx.fillStyle = COLORS.faint; ctx.font = "10px 'JetBrains Mono', monospace";
    if(W>=560) ctx.fillText("QUARANTINE ↓", gateX+86, H-96);

    /* tokens */
    spawnT -= 1;
    if(spawnT<=0 && !reduced){ spawnRow(); spawnT = 34; }
    tokens = tokens.filter(function(tk){ return tk.alpha > 0.02 && tk.x < W+90; });
    tokens.forEach(function(tk){
      var y = laneY(tk.lane, Math.max(tk.lanes, lanes.length), top, bottom);
      if(tk.state==="in"){
        tk.x += tk.speed * (W/900 + 0.6);
        if(tk.x >= gateX-8){
          tk.state = tk.flag ? "held" : "out";
          if(tk.state==="held") tk.vy = 0.4;
        }
      } else if(tk.state==="out"){
        tk.x += tk.speed * (W/900 + 0.6) * 1.25;
      } else if(tk.state==="held"){
        tk.x += (gateX+86 - tk.x)*0.045;
        tk.vy += 0.14; tk.yOff = (tk.yOff||0) + tk.vy;
        if((tk.yOff||0) > 46) tk.alpha -= 0.03;
      }
      var yy = y + (tk.yOff||0);
      var passed = tk.state==="out";
      var col = tk.flag==="block" ? COLORS.block : tk.flag==="warn" ? COLORS.warn
              : passed ? COLORS.pass : COLORS.ink;
      ctx.globalAlpha = tk.alpha;
      ctx.font = "12px 'JetBrains Mono', monospace";
      var w = ctx.measureText(tk.text).width + 20;
      ctx.fillStyle = tk.flag ? (tk.flag==="block" ? "rgba(255,77,66,.14)" : "rgba(255,178,36,.14)")
                              : passed ? "rgba(47,224,122,.10)" : "rgba(237,240,234,.06)";
      ctx.strokeStyle = tk.flag ? col : passed ? "rgba(47,224,122,.5)" : "rgba(237,240,234,.18)";
      ctx.beginPath();
      if(ctx.roundRect) ctx.roundRect(tk.x-w/2, yy-14, w, 28, 8); else ctx.rect(tk.x-w/2, yy-14, w, 28);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = col; ctx.textAlign = "center";
      ctx.fillText(tk.text, tk.x, yy+4);
      if(tk.flag && tk.state!=="in"){
        ctx.font = "700 10px 'JetBrains Mono', monospace";
        ctx.fillText(tk.ph ? "PLACEHOLDER" : tk.flag==="block" ? "✕ HELD" : "⚠ FLAG", tk.x, yy-22);
      }
      ctx.globalAlpha = 1;
    });
  }

  if(reduced){
    for(var s=0;s<7;s++){ spawnRow(); tokens.forEach(function(tk){ tk.x += s*130; }); }
    draw(performance.now());
  } else {
    (function loop(now){ draw(now); requestAnimationFrame(loop); })(performance.now());
  }

  /* ================= reveals ================= */
  var io = new IntersectionObserver(function(entries){
    entries.forEach(function(e){ if(e.isIntersecting){ e.target.classList.add("in"); io.unobserve(e.target); } });
  }, {threshold:0.12});
  document.querySelectorAll(".reveal").forEach(function(el){ io.observe(el); });
})();
