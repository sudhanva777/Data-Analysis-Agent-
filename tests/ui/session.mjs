import {JSDOM,CookieJar} from 'jsdom'
import {readdirSync} from 'node:fs'
import {randomUUID} from 'node:crypto'
if (process.env.QA_TEST_DB !== '1') throw Error('Requires a disposable local test environment')
import {fileURLToPath,pathToFileURL} from 'node:url'
if(process.env.QA_TEST_DB!=='1')throw Error('Requires a disposable local test environment')
const jar=new CookieJar(), email=randomUUID()+'@example.com',pwd=randomUUID()+'Aa9!'
const folder=fileURLToPath(new URL('../../frontend/dist/assets/',import.meta.url))
const bundle=folder+readdirSync(folder).find(s=>/^index-.*\.js$/.test(s))
async function mount(path){
 const {window:w}=new JSDOM('<div id="root"></div>', {pretendToBeVisual:true,url:'http://127.0.0.1:5173'+path,cookieJar:jar})
 w.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){},addListener(){},removeListener(){}})
 w.ResizeObserver=class{observe(){} unobserve(){} disconnect(){}}
 w.HTMLElement.prototype.scrollIntoView=()=>{}
 for(const k of ['window','document','navigator','history','location','matchMedia','XMLHttpRequest','FormData','Event','CustomEvent','MutationObserver','ResizeObserver','Node','Element','HTMLElement','localStorage','sessionStorage','requestAnimationFrame','cancelAnimationFrame','getComputedStyle']) Object.defineProperty(globalThis,k,{value:w[k],configurable:true})
 await import(pathToFileURL(bundle).href+'?'+Math.random())
}
const el=s=>document.querySelector(s)
async function wait(s){
 for(let i=0;i<200;i++){if(el(s))return;await new Promise(r=>setTimeout(r,80))}
 throw Error('Missing '+s+' on '+location.pathname)
}
function fill(id,v){
 const e=el('#'+id)
 Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set.call(e,v)
 e.dispatchEvent(new Event('input',{bubbles:true}))
}
const signout='[aria-label="Sign Out"]'
await mount('/register')
await wait('#confirmPassword')
fill('name','Test Example');fill('email',email);fill('password',pwd);fill('confirmPassword',pwd);el('#terms').click()
await new Promise(r=>setTimeout(r,100))
el('button[type=submit]').click()
await wait(signout)
console.log('registered',location.pathname)
if(document.cookie.includes('insightflow_session') || localStorage.getItem('insightflow_auth'))throw Error('credential exposed')
await mount('/dashboard')
await wait(signout)
console.log('remount',location.pathname)
el(signout).click()
await wait('#password')
console.log('logout',location.pathname)
await mount('/dashboard')
await wait('#password')
console.log('guard',location.pathname)
fill('email',email);fill('password',pwd)
await new Promise(r=>setTimeout(r,100))
el('button[type=submit]').click()
await wait(signout)
console.log('login',location.pathname)
process.exit(0)
