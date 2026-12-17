const chromium=require('@sparticuz/chromium'); const puppeteer=require('puppeteer-core');
const B=process.env.BASE||'http://127.0.0.1:8000', OUT=(process.env.OUT||'./screenshots_fraud/'); const sleep=ms=>new Promise(r=>setTimeout(r,ms));
require('fs').mkdirSync(OUT,{recursive:true});
(async()=>{ const b=await puppeteer.launch({executablePath:await chromium.executablePath(),args:[...chromium.args,'--no-sandbox'],headless:'shell'}); const p=await b.newPage(); const errs=[],bad=[],steps=[];
 p.on('console',m=>{ if(m.type()==='error') errs.push(m.text().slice(0,160)) }); p.on('pageerror',e=>errs.push('PAGEERROR '+e.message.slice(0,160))); p.on('response',r=>{ if(r.status()>=400) bad.push(r.status()+' '+r.url().replace(B,'')) });
 await p.setViewport({width:1366,height:850}); const ok=(n,c)=>{steps.push((c?'PASS ':'FAIL ')+n)}; const shot=async n=>{await sleep(500);await p.screenshot({path:OUT+n})};
 await p.goto(B+'/accounts/login/',{waitUntil:'networkidle0'}); await p.type('input[name=username]','wanjiru'); await p.type('input[name=password]','Str0ng-Passw0rd!x'); await Promise.all([p.waitForNavigation({waitUntil:'networkidle0'}),p.click('button[type=submit]')]);
 ok('login lands on dashboard with welcome tour', (await p.$('#welcomeModal.show'))!==null); await shot('1_dashboard_welcome_tour.png');
 await p.click('#welcomeModal .btn-primary'); await sleep(600);
 // ---- import wizard with the real file input
 await p.goto(B+'/fraud/import/',{waitUntil:'networkidle0'}); const input=await p.$('input[type=file]'); await input.uploadFile(require('path').resolve(__dirname,'..','sample_data','synthetic_transactions.csv')); await sleep(400);
 ok('upload step shows file card and enables button', await p.$eval('[data-dz-submit]',e=>!e.disabled)); await shot('2_import_choose_file.png');
 await Promise.all([p.waitForNavigation({waitUntil:'networkidle0',timeout:20000}),p.click('[data-dz-submit]')]);
 ok('reached the column-matching step', p.url().includes('/map/')); await shot('3_import_match_columns.png');
 const auto=await p.$$eval('select[id^=map_]',els=>els.filter(e=>e.value).length); ok('columns were guessed automatically ('+auto+' of 10)',auto>=9);
 await Promise.all([p.waitForNavigation({waitUntil:'networkidle0'}),p.click('button[type=submit].btn-primary')]);
 ok('reached the data-check step', p.url().includes('/review/')); await shot('4_import_check_data.png');
 const txt=await p.evaluate(()=>document.body.innerText); ok('review says 300 ready and 6 skipped', /300/.test(txt) && /Rows that will be skipped/.test(txt));
 await Promise.all([p.waitForNavigation({waitUntil:'networkidle0',timeout:60000}),p.click('form[action*=confirm] button')]);
 ok('import finished', p.url().match(/\/import\/\d+\/$/)!==null); await shot('5_import_result.png');
 // ---- screens
 await p.goto(B+'/fraud/?risk_level=high_risk&ordering=-risk_score',{waitUntil:'networkidle0'}); ok('transaction list renders rows', (await p.$$('tbody tr')).length>0); await shot('6_transactions_list.png');
 const href=await p.$eval('tbody a.row-link',a=>a.href); await p.goto(href,{waitUntil:'networkidle0'}); ok('detail explains why', /Why was it rated this way/.test(await p.evaluate(()=>document.body.innerText))); await shot('7_transaction_detail.png');
 await p.goto(B+'/fraud/alerts/',{waitUntil:'networkidle0'}); await shot('8_fraud_alerts.png');
 const al=await p.$eval('tbody a.row-link',a=>a.href); await p.goto(al,{waitUntil:'networkidle0'});
 await p.select('select[name=resolution]','not_fraud'); await p.type('#rn','Verified by phone'); await Promise.all([p.waitForNavigation({waitUntil:'networkidle0'}),p.click('form input[value=resolve] ~ button.btn-primary')]);
 ok('alert resolved with a note', /Verified by phone/.test(await p.evaluate(()=>document.body.innerText))); await shot('9_alert_resolved.png');
 await p.goto(B+'/fraud/analytics/',{waitUntil:'networkidle0'}); await sleep(900); const canv=await p.$$eval('canvas',c=>c.map(x=>x.id+':'+(x.width>0&&x.height>0))); ok('analytics draws '+canv.length+' charts',canv.length===4&&canv.every(x=>x.endsWith('true'))); await p.screenshot({path:OUT+'10_fraud_analytics.png',fullPage:false});
 await p.goto(B+'/fraud/settings/',{waitUntil:'networkidle0'}); await shot('11_detection_settings.png');
 await p.goto(B+'/dashboard/',{waitUntil:'networkidle0'}); ok('dashboard shows fraud overview', /Financial fraud overview/.test(await p.evaluate(()=>document.body.innerText))); await shot('12_dashboard_with_fraud.png');
 // mobile
 await p.setViewport({width:390,height:844,isMobile:true,hasTouch:true,deviceScaleFactor:2}); await p.goto(B+'/fraud/',{waitUntil:'networkidle0'}); const ov=await p.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth+2); ok('transactions list has no sideways scroll on a phone',!ov); await shot('13_transactions_on_phone.png');
 await b.close(); console.log(steps.join('\n')); console.log('console errors:',errs.length,JSON.stringify([...new Set(errs)])); console.log('failed requests:',JSON.stringify([...new Set(bad)]));
})().catch(e=>{console.error('FAIL',e.message);process.exit(1)});
