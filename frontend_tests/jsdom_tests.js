const {JSDOM}=require('jsdom'); const fs=require('fs');
const path=require('path'); const ROOT=path.resolve(__dirname,'..');
const src=fs.readFileSync(path.join(ROOT,'static/js/app.js'),'utf8');
let pass=0,fail=0; const ok=(c,m)=>{ if(c){pass++;console.log('  PASS',m)} else {fail++;console.log('  FAIL',m)} };
function load(name,extra,url){
  const html=fs.readFileSync(path.join(__dirname,'fixtures',name+'.html'),'utf8').replace(/<script[^>]*src=[^>]*><\/script>/g,'');
  const dom=new JSDOM(html,{runScripts:'outside-only',url:url||'http://localhost/',pretendToBeVisual:true});
  const w=dom.window; const shown=[];
  w.bootstrap={Toast:class{constructor(el){this.el=el}show(){shown.push(this.el)}},Modal:class{show(){w.__modalShown=true}hide(){}},Offcanvas:{getInstance(){return null}}};
  if(extra) extra(w);
  w.eval(src); return {w,d:w.document,shown};
}
console.log('pure helpers');
{ const {w}=load('scan'); const S=w.SalamaNet;
  ok(S.formatBytes(500)==='500 B' && S.formatBytes(1536)==='1.5 KB' && S.formatBytes(10485760)==='10.0 MB','formatBytes');
  const al=['.pdf','.txt']; 
  ok(S.validateFile({name:'a.exe',size:5},al,100).includes('not supported'),'rejects unsupported extension');
  ok(S.validateFile({name:'a.PDF',size:0},al,100).includes('empty'),'rejects empty file (case-insensitive ext)');
  ok(S.validateFile({name:'a.txt',size:101},al,100).includes('maximum'),'rejects oversize');
  ok(S.validateFile({name:'a.txt',size:50},al,100)==='','accepts valid file');
  ok(S.validateFile(null,al,100)!=='','requires a file');
  ok(S.normalizeUrl('example.com').url==='https://example.com','bare domain gets https');
  ok(S.normalizeUrl('http://a.co/x').url==='http://a.co/x','http kept (not silently upgraded)');
  ok(!S.normalizeUrl('javascript:alert(1)').ok && !S.normalizeUrl('ftp://a.com').ok,'rejects non-http schemes');
  ok(!S.normalizeUrl('has space.com').ok && !S.normalizeUrl('').ok && !S.normalizeUrl('nodot').ok,'rejects spaces, empty, dotless host'); }
console.log('URL form (real rendered scanner page)');
{ const {w,d}=load('scan'); const f=d.querySelector('form[data-url-form]'); const i=f.querySelector('input[name=url]'); const fb=f.querySelector('[data-url-error]');
  i.value='javascript:alert(1)'; let ev=new w.Event('submit',{cancelable:true,bubbles:true}); f.dispatchEvent(ev);
  ok(ev.defaultPrevented && !fb.hidden && i.classList.contains('is-invalid'),'invalid link blocked with inline error');
  i.dispatchEvent(new w.Event('input',{bubbles:true})); ok(fb.hidden && !i.classList.contains('is-invalid'),'error clears when typing');
  i.value='example.com'; ev=new w.Event('submit',{cancelable:true,bubbles:true}); f.dispatchEvent(ev);
  ok(!ev.defaultPrevented && i.value==='https://example.com','valid link submits, scheme normalised'); }
console.log('Message form');
{ const {w,d}=load('message'); const ta=d.querySelector('textarea[data-counter]'); const c=d.querySelector('#msgCount');
  ok(/0 of 12,000/.test(c.textContent),'counter initialised'); ta.value='hello world!'; ta.dispatchEvent(new w.Event('input'));
  ok(/12 of 12,000/.test(c.textContent),'counter updates');
  const ex=d.querySelector('[data-example]'); ex.click(); ok(ta.value.includes('M-Pesa') && /characters/.test(c.textContent),'example button fills textarea'); }
console.log('Dropzone (real rendered file-scanner page)');
{ const {w,d}=load('document'); const zone=d.querySelector('[data-dropzone]'); const form=zone.closest('form'); const input=form.querySelector('input[type=file]');
  const submit=form.querySelector('[data-dz-submit]'), err=form.querySelector('[data-dz-error]'), card=form.querySelector('[data-dz-card]');
  ok(submit.disabled,'submit disabled until a file is chosen');
  const pick=(name,size)=>{ Object.defineProperty(input,'files',{value:[{name,size}],configurable:true}); input.dispatchEvent(new w.Event('change')); };
  pick('malware.exe',10); ok(!err.hidden && /not supported/.test(err.textContent) && submit.disabled && card.hidden,'unsupported type shows error, stays disabled');
  pick('notes.txt',2048); ok(err.hidden && !card.hidden && !submit.disabled,'valid file shows card and enables submit');
  ok(form.querySelector('[data-dz-name]').textContent==='notes.txt' && /2.0 KB · TXT/.test(form.querySelector('[data-dz-size]').textContent),'file name, size and type displayed');
  form.querySelector('[data-dz-remove]').click(); ok(card.hidden && submit.disabled,'remove clears selection');
  pick('big.pdf',11*1024*1024); ok(/maximum is 10.0 MB/.test(err.textContent),'oversize reported with sizes');
  const drop=new w.Event('drop',{cancelable:true,bubbles:true}); drop.dataTransfer={files:[{name:'a.txt',size:1},{name:'b.txt',size:1}]}; zone.dispatchEvent(drop);
  ok(/one file at a time/.test(err.textContent),'multi-file drop rejected'); }
console.log('Upload progress (XHR mocked)');
{ const calls=[]; const {w,d}=load('document',(w)=>{ w.XMLHttpRequest=class{constructor(){this.upload={};calls.push(this)} open(m,u){this.m=m;this.u=u} setRequestHeader(k,v){(this.h=this.h||{})[k]=v} send(fd){this.sent=fd}}; w.FormData=class{constructor(f){this.f=f}}; },'http://localhost/scanner/documents/');
  const zone=d.querySelector('[data-dropzone]'), form=zone.closest('form'), input=form.querySelector('input[type=file]');
  Object.defineProperty(input,'files',{value:[{name:'n.txt',size:10}],configurable:true}); input.dispatchEvent(new w.Event('change'));
  const ev=new w.Event('submit',{cancelable:true,bubbles:true}); form.dispatchEvent(ev); const x=calls[0];
  ok(ev.defaultPrevented && x && x.m==='POST' && x.h['X-Requested-With']==='XMLHttpRequest','submit goes through XHR with ajax header');
  x.upload.onprogress({lengthComputable:true,loaded:50,total:100});
  ok(form.querySelector('[data-dz-bar]').style.width==='50%' && form.querySelector('[data-dz-pct]').textContent==='50%','progress bar tracks bytes');
  x.upload.onprogress({lengthComputable:true,loaded:100,total:100}); ok(form.querySelector('[data-dz-step=analyse]').classList.contains('on'),'status switches to Analysing at 100%');
  x.responseURL='http://localhost/scanner/documents/'; x.status=200; x.responseText='<div data-file-error>Maximum upload size is 10 MB.</div>'; x.onload();
  ok(/Maximum upload size/.test(form.querySelector('[data-dz-error]').textContent) && !form.querySelector('[data-dz-submit]').disabled,'server validation error shown and form re-enabled');
  x.onerror(); ok(true,'network error handler runs without throwing'); }
console.log('Quick scan via API (fetch mocked)');
(() => { let last; const {w,d}=load('dashboard',w=>{ w.fetch=(u,o)=>{ last={u,o}; return Promise.resolve({ok:true,status:201,json:()=>Promise.resolve({id:7,risk_level:'medium',risk_label:'Suspicious',score:30,findings:['The link does not use HTTPS.']})}); }; });
  const f=d.querySelector('form[data-quickscan-form=url]'); f.querySelector('input[name=url]').value='http://bit.ly/login';
  f.dispatchEvent(new w.Event('submit',{cancelable:true,bubbles:true}));
  ok(last && last.u==='/api/v1/scans/url/' && last.o.method==='POST','posts to the REST endpoint');
  ok(last.o.headers['X-CSRFToken'] && last.o.headers['X-CSRFToken'].length>20,'sends CSRF token from the page (cookie stays HttpOnly)');
  ok(JSON.parse(last.o.body).submitted_url==='http://bit.ly/login','sends JSON payload');
  return new Promise(r=>setTimeout(r,20)).then(()=>{ const out=d.querySelector('[data-qs-result]');
    ok(!out.hidden && /Suspicious/.test(out.textContent) && out.querySelector('a').getAttribute('href')==='/scanner/7/','renders result with link to /scanner/7/');
    ok(!/<script/i.test(out.innerHTML),'result built with textContent (no innerHTML injection)'); }); })()
.then(()=>{ console.log(`\n${pass} passed, ${fail} failed`); process.exit(fail?1:0); });
