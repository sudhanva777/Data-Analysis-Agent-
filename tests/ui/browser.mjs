import { createRequire } from 'node:module';
import { randomUUID } from 'node:crypto';
import { execFileSync } from 'node:child_process';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { checkPublicForms, checkRateLimit } from './public.mjs';
if (process.env.QA_TEST_DB !== '1') throw Error('Start the disposable local test environment first');
checkRecord('ready');
const { chromium } = createRequire(import.meta.url)('playwright');
const browser = await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined,
  headless:true, args:process.env.CHROMIUM_FLAGS?.split(' ') || []});
const base = 'http://127.0.0.1:5173';
const ctx = await browser.newContext({viewport:{width:1440,height:960}});
const page=await ctx.newPage();
page.setDefaultTimeout(30000);
const email=randomUUID()+'@example.com', pwd=randomUUID()+'!A3';
const second=randomUUID()+'@example.com';
function checkRecord(action,email,uid){
 try {
  execFileSync(process.env.PYTHON || 'python',['-m','tests.ui.session_check'],{
   cwd:fileURLToPath(new URL('../../',import.meta.url)),
   input:JSON.stringify({action,email,uid}),stdio:'pipe',
  });
 } catch {
  throw Error('Separate disposable PostgreSQL verification failed at '+action);
 }
}
const errors=[];
page.on('pageerror',e=>{ errors.push(e.name);console.log('page exception',e.name); });
page.on('console',m=>{if(m.type()==='error' && !m.text().includes('Failed to load resource'))errors.push('console error');});
page.on('response',r=>{if(r.url().includes('/api/'))console.log(new URL(r.url()).pathname,r.status());});
const submit = () => page.locator('button[type=submit]').click();
const signout='[aria-label="Sign Out"]';
const ready=async()=>{await page.waitForURL('**/dashboard');await page.waitForSelector(signout);};
const response=(route)=>page.waitForResponse(r=>new URL(r.url()).pathname==='/api/'+route);
async function signup(address){
 await page.goto(base+'/register');
 await page.fill('#name','Test Member'); await page.fill('#email',address);
 await page.fill('#password',pwd); await page.fill('#confirmPassword',pwd); await page.check('#terms');
}
async function register(address){
 await signup(address);
 const req=response('auth/register');
 await submit();
 const r=await req;
 assert.equal(r.status(),201);
 const data=await r.json();
 assert.ok(!data.token && data.user?.id);
 await ready();
 checkRecord('registered',address,data.user.id);
 return data.user.id;
}
async function upload(name,buffer){
 await page.getByRole('button',{name:'Upload',exact:true}).first().click();
 await page.locator('input[type=file]').first().setInputFiles({name,mimeType:name.endsWith('csv')?'text/csv':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer});
 const pending=response('upload');
 await page.getByRole('button',{name:'Upload 1 file',exact:true}).click();
 assert.equal((await pending).status(),200);
 await page.waitForFunction(n=>document.querySelector('#chat-input')?.placeholder.includes(n),name);
}
async function ask(question){
 await page.fill('#chat-input',question);
 const pending=response('query');
 await page.press('#chat-input','Enter');
 const result=await pending;
 assert.equal(result.status(),200);
 return result.json();
}
async function login(password,expected){
 await page.fill('#email',email); await page.fill('#password',password);
 const req=response('auth/login');await submit();assert.equal((await req).status(),expected);
}
try {
 await checkPublicForms(page,base);
 await register(email);
 assert.ok((await ctx.cookies()).some(c=>c.name==='insightflow_session'&&c.httpOnly&&c.sameSite==='Strict'));
 assert.ok(await page.evaluate(()=>!document.cookie.includes('insightflow_session')&&!localStorage.getItem('insightflow_auth')));
 await page.reload();await ready();
 const other=await ctx.newPage();await other.goto(base+'/dashboard');await other.waitForSelector(signout);
 await upload('sales.csv', Buffer.from('Product,Quantity,Price\nLaptop,2,50000\nMouse,5,500\nKeyboard,3,1000\n'));
 assert.equal((await ask('What is the total revenue?')).table.rows[0].Revenue,105500);
 assert.equal((await ask('Which product has the highest revenue?')).table.rows[0].Product,'Laptop');
 const chart=await ask('Generate a bar chart');
 assert.ok(chart.chart_url);
 assert.equal((await ctx.request.get(base+chart.chart_url)).status(),200);
 await page.getByText('Chart',{exact:true}).last().click();
 const download=page.waitForEvent('download');
 await page.getByLabel('Export analysis as PDF report').last().click();
 const file=await download;
 assert.equal(await file.failure(),null);
 const pdf=await readFile(await file.path());
 assert.ok(pdf.subarray(0,4).equals(Buffer.from('%PDF')) && pdf.includes(Buffer.from('/Subtype /Image')));
 assert.match(file.suggestedFilename(),/\.pdf$/);
 const excel=execFileSync(process.env.PYTHON || 'python',['-c', "import io,sys,pandas as pd; b=io.BytesIO(); pd.DataFrame({'Department':['IT','HR','IT','Sales'],'Salary':[50000,40000,60000,45000]}).to_excel(b,index=False);sys.stdout.buffer.write(b.getvalue())"]);
 await upload('staff.xlsx',excel);
 assert.equal((await ask('What is the average salary in IT?')).table.rows[0].Salary,55000);
 const comparison=await ask('Show department-wise salary comparison');
 assert.equal(comparison.table.rows.length,3);
 assert.equal(comparison.table.rows.find(row=>row.Department==='IT').Salary,55000);
 assert.equal((await ask('Identify missing values')).table.rows[0].Missing,0);
 assert.ok((await (await ctx.request.get(base+'/api/insights/staff.xlsx')).json()).insights);
 const replay=await browser.newContext({storageState:await ctx.storageState()});
 await page.click(signout);await page.waitForURL('**/login');await other.waitForURL('**/login');
 assert.ok(!(await ctx.cookies()).some(c=>c.name==='insightflow_session'));
 assert.equal((await replay.request.get(base+'/api/auth/me')).status(),401);
 await replay.close();
 await other.close();await page.goto(base+'/dashboard');await page.waitForURL('**/login');
 await signup(email);const duplicate=response('auth/register');await submit();assert.equal((await duplicate).status(),400);
 await page.goto(base+'/login');await login(pwd+'wrong',401);await login(pwd,200);await ready();
 assert.equal((await ctx.request.get(base+'/api/datasets/staff.xlsx')).status(),200);
 const history=await (await ctx.request.get(base+'/api/history')).json();
 assert.ok(history.logs.some(item=>item.question==='What is the total revenue?'));
 await page.getByRole('button',{name:'What is the total revenue?'}).click();
 await page.getByText('Table',{exact:true}).click();
 await page.getByText('105500',{exact:true}).waitFor();
 await page.click(signout);await page.waitForURL('**/login');
 const uid=await register(second);
 await page.getByText('No past questions yet').waitFor();
 await page.getByText('No datasets uploaded yet').waitFor();
 for(const [path,code] of [['/api/datasets/sales.csv',404],[chart.chart_url,404],['/api/history',200]]){
  const r=await ctx.request.get(base+path);assert.equal(r.status(),code);
  if(code===200)assert.equal((await r.json()).count,0);
 }
 const headers={'X-Session-Mode':'cookie'};
 assert.equal((await ctx.request.delete(base+'/api/datasets/sales.csv',{headers})).status(),404);
 await upload('sales.csv',Buffer.from('Product,Quantity,Price\nWidget,3,7\n'));
 assert.equal((await ask('What is the total revenue?')).table.rows[0].Revenue,21);
 checkRecord('expire',second,uid);
 await page.reload();
 await page.waitForURL('**/login');
 assert.equal((await ctx.request.get(base+'/api/auth/me')).status(),401);
 await login(pwd,200);
 await ready();
 checkRecord('cleaned',second,uid);
 await page.waitForFunction(()=>document.querySelector('#chat-input')?.placeholder.includes('sales.csv'));
 assert.equal((await ask('What is the total revenue?')).table.rows[0].Revenue,105500);
 await page.click(signout);await page.waitForURL('**/login');
 await checkRateLimit(page,base);
 assert.deepEqual(errors,[]);
 console.log('Browser checks passed',browser.version());
} finally { await browser.close(); }
