#!/usr/bin/env node
// 离线规则模拟器：不碰真站，用本地样本跑通五段规则链
// 用法: node rule_sim.mjs --source 书源.json --dir 样本目录 [--key 关键词] [--stage all|search|detail|toc|content]
const vm=require('vm'),fs=require('fs'),path=require('path');
function arg(n,d){const i=process.argv.indexOf('--'+n);return i>0?process.argv[i+1]:d;}
const srcFile=arg('source'),dir=arg('dir'),key=arg('key','测试'),stage=arg('stage','all');
if(!srcFile||!dir){console.error('用法: node rule_sim.mjs --source 书源.json --dir 样本目录 [--key 关键词] [--stage all|search|detail|toc|content]');process.exit(2);}
const src=JSON.parse(fs.readFileSync(srcFile,'utf8'));
const map=JSON.parse(fs.readFileSync(path.join(dir,'map.json'),'utf8'));
const LOG=[];
function sample(url){
  const u=String(url).split(',{')[0];
  const m=map.find(function(x){return u.indexOf(x.match)>=0});
  if(!m){throw new Error('[NO SAMPLE] url='+JSON.stringify(u)+' 已注册='+JSON.stringify(map.map(function(z){return z.match})));}
  const p=path.join(dir,m.file);
  return m.binary?fs.readFileSync(p,'latin1'):fs.readFileSync(p,'utf8');
}
let LAST=null;const store={};
const Packages={io:{legado:{app:{help:{http:{StrResponse:function(u,b){LAST={url:String(u),body:String(b)};return LAST;}}}}}}};
const javaStub={
  ajax:function(u){return sample(u);},
  get:function(u){const s=sample(u);return {body:function(){return s},statusCode:function(){return 200},header:function(){return ''}};},
  post:function(u){return sample(u);},
  put:function(k,v){store[k]=v;return v;},
  getString:function(){return '';},
  longToast:function(m){LOG.push('[toast] '+m);},
  log:function(m){LOG.push('[log] '+m);},
  base64DecodeToByteArray:function(){return [];},
  timeFormat:function(x){var d=new Date(Number(x));return d.getFullYear()+'/'+(d.getMonth()+1)+'/'+d.getDate()+' '+d.getHours()+':'+d.getMinutes();}
};
const sourceStub={bookSourceUrl:src.bookSourceUrl,key:src.bookSourceUrl,
  get:function(k){return store[k]||'';},put:function(k,v){store[k]=v;return v;},
  getVariable:function(){return '';},getLoginHeaderMap:function(){return {};},getLoginInfoMap:function(){return {};}};
const G={Packages,java:javaStub,source:sourceStub,JSON:JSON,Math:Math,String:String,Number:Number,Array:Array,Object:Object,RegExp:RegExp,Date:Date,parseInt:parseInt,parseFloat:parseFloat,isNaN:isNaN,
  console:{log:function(){LOG.push('[js] '+Array.prototype.join.call(arguments,' '));}}};
G.atob=function(x){return Buffer.from(String(x),'base64').toString('binary');};G.btoa=function(x){return Buffer.from(String(x),'binary').toString('base64');};
const ctx=vm.createContext(G);
if(src.jsLib){vm.runInContext(src.jsLib,ctx);}
function run(code,vars){if(vars){Object.assign(G,vars);}return vm.runInContext(code,ctx);}
function runLC(url,body){LAST=null;try{Object.assign(G,{result:{url:function(){return url},body:function(){return body}}});vm.runInContext('(function(){'+String(src.loginCheckJs||'')+'\n'+'})()',ctx);}catch(e){LOG.push('[loginCheckJs 报错] '+e.message);}return LAST?LAST.body:body;}
function evalJP(rule,jobj){if(jobj==null)return '';const alts=String(rule).split('||');for(let i=0;i<alts.length;i++){let a=alts[i].trim();if(a.indexOf('$.')!==0)continue;let cur=jobj;const parts=a.replace(/^\$\.?/,'').split('.');for(let k=0;k<parts.length;k++){cur=(cur==null)?null:cur[parts[k]];}if(cur!=null&&cur!=='')return cur;}return '';}
function evalRule(rule,vars){if(rule==null||rule==='')return '';const r=String(rule);if(r.indexOf('<js>')===0){return run(r.slice(4).replace(/<\/js>\s*$/,''),vars);}if(r.indexOf('@js:')===0){return run(r.slice(4),vars);}if(r.indexOf('$.')===0||r.indexOf('||')>=0){return evalJP(r,vars.json);}if(vars.json&&typeof vars.json==='object'&&Object.prototype.hasOwnProperty.call(vars.json,r)){return vars.json[r];}return evalJP(r,vars.json);}
function pick(ruleObj,obj,vars){const out={};for(const k of Object.keys(ruleObj||{})){out[k]=evalRule(ruleObj[k],{result:vars.result,baseUrl:vars.baseUrl,json:obj});}return out;}
function asArr(v){if(Array.isArray(v))return v;if(typeof v==='string'&&v.charAt(0)==='[')try{return JSON.parse(v);}catch(e){return [];}return [];}
const R={};let bookUrl='';
function doSearch(){
  let u=String(src.searchUrl||'').split(',{')[0].replace(/\{\{key\}\}/g,encodeURIComponent(key)).replace(/\{\{page\}\}/g,1);
  const body=sample(u);const fixed=runLC(u,body);
  const arr=asArr(evalRule(src.ruleSearch.bookList,{result:fixed,baseUrl:u,json:null}));
  const items=arr.map(function(it){return pick(src.ruleSearch,it,{result:JSON.stringify(it),baseUrl:u});});
  R.search={url:u,count:items.length,first:items[0]||null};
  if(items[0]&&items[0].bookUrl)bookUrl=String(items[0].bookUrl);
  return items;
}
function doDetail(url){
  const body=sample(url);const fixed=runLC(url,body);let j=null;try{j=JSON.parse(fixed);}catch(e){LOG.push('[详情不是 JSON] '+fixed.slice(0,80));}
  const out=pick(src.ruleBookInfo,j,{result:fixed,baseUrl:url});
  R.detail={url:url,name:out.name,author:out.author,kind:out.kind,updateTime:out.updateTime,lastChapter:out.lastChapter,intro:String(out.intro||'').slice(0,40),tocUrl:out.tocUrl,coverUrl:out.coverUrl};
  return out;
}
function doToc(tocUrl){
  const body=sample(tocUrl);const fixed=runLC(tocUrl,body);
  const arr=asArr(evalRule(src.ruleToc.chapterList,{result:fixed,baseUrl:tocUrl,json:null}));
  const items=arr.map(function(it){return pick(src.ruleToc,it,{result:JSON.stringify(it),baseUrl:tocUrl});});
  R.toc={url:tocUrl,count:items.length,first:items[0]||null};
  return items;
}
function doContent(u){
  const body=sample(u);const fixed=runLC(u,body);let j=null;try{j=JSON.parse(fixed);}catch(e){}
  const c=evalRule(src.ruleContent.content,{result:fixed,baseUrl:u,json:j});
  const s=String(c);
  R.content={url:u,len:s.length,br:(s.match(/<br>/g)||[]).length,head:s.replace(/<[^>]+>/g,'').slice(0,80)};
  return s;
}
try{
  const s=doSearch();
  let d=null,t=null;
  if(stage==='all'||stage==='detail'||stage==='toc'||stage==='content'){
    if(bookUrl){d=doDetail(bookUrl);
      if(d.tocUrl&&(stage==='all'||stage==='toc'||stage==='content')){t=doToc(String(d.tocUrl));
        if(t.length&&(stage==='all'||stage==='content')){doContent(String(t[0].chapterUrl));}
      }
    }
  }
  console.log(JSON.stringify(R,null,2));
  if(LOG.length)console.log('--- 日志 ---');
  LOG.slice(0,20).forEach(function(l){console.log(l);});
  process.exit(0);
}catch(e){console.log('FAIL: '+e.message);LOG.forEach(function(l){console.log(l);});process.exit(1);}