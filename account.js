/* Kullanıcı hesabı: Firebase Authentication + Firestore (REST, ek kütüphane yok).
   Favori ve okundu bilgisi girişte kullanıcının profilinde (users/{uid}), girişsizken bu tarayıcıda durur.
   Parola bu sitede saklanmaz; doğrudan Firebase'e gider. */
const Account=(()=>{
const LS={get(k,d){try{return JSON.parse(localStorage.getItem(k))??d}catch(e){return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}},del(k){try{localStorage.removeItem(k)}catch(e){}}};
const FIELDS=["favs","read"];
let cfg=null,ses=LS.get("hy-session",null),tok=null,flushing=null;
const sets=Object.fromEntries(FIELDS.map(f=>[f,new Set(LS.get("hy-"+f,[]))]));
const listeners=[];
const changed=()=>listeners.forEach(f=>f());
const store=()=>FIELDS.forEach(f=>LS.set("hy-"+f,[...sets[f]]));
const ERR={EMAIL_EXISTS:"Bu e-posta ile zaten bir hesap var.",INVALID_LOGIN_CREDENTIALS:"E-posta veya parola hatalı.",INVALID_PASSWORD:"E-posta veya parola hatalı.",EMAIL_NOT_FOUND:"E-posta veya parola hatalı.",INVALID_EMAIL:"E-posta adresi geçersiz.",WEAK_PASSWORD:"Parola en az 6 karakter olmalı.",PASSWORD_DOES_NOT_MEET_REQUIREMENTS:"Parola yeterince güçlü değil.",TOO_MANY_ATTEMPTS_TRY_LATER:"Çok fazla deneme yapıldı. Biraz sonra yeniden dene.",USER_DISABLED:"Bu hesap kapatılmış.",OPERATION_NOT_ALLOWED:"E-posta ile giriş bu projede açılmamış."};
async function call(url,opt){
 let r;try{r=await fetch(url,opt)}catch(e){throw Object.assign(new Error("Bağlantı kurulamadı. İnternetini kontrol edip yeniden dene."),{net:true})}
 const b=await r.json().catch(()=>({}));
 if(!r.ok){const m=(b.error&&(b.error.message||b.error.status)||"").split(" ")[0];throw Object.assign(new Error(ERR[m]||"İşlem tamamlanamadı ("+(m||r.status)+")."),{code:m,status:r.status})}
 return b;
}
const post=(u,b)=>call(u,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(b)});
const auth=(op,b)=>post(`https://identitytoolkit.googleapis.com/v1/accounts:${op}?key=${encodeURIComponent(cfg.apiKey)}`,b);
const root=()=>`projects/${cfg.projectId}/databases/(default)/documents`;
const doc=()=>`${root()}/users/${ses.uid}`;
const API="https://firestore.googleapis.com/v1/";
function begin(b){ses={uid:b.localId,email:b.email,refresh:b.refreshToken};tok={v:b.idToken,exp:Date.now()+(+b.expiresIn-60)*1e3};LS.set("hy-session",ses)}
function clear(){ses=tok=null;["hy-session","hy-queue"].forEach(LS.del);FIELDS.forEach(f=>{sets[f].clear();LS.del("hy-"+f)});changed()}
async function token(){
 if(tok&&Date.now()<tok.exp)return tok.v;
 let b;try{b=await call(`https://securetoken.googleapis.com/v1/token?key=${encodeURIComponent(cfg.apiKey)}`,{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:new URLSearchParams({grant_type:"refresh_token",refresh_token:ses.refresh})})}
 catch(e){if(["TOKEN_EXPIRED","USER_DISABLED","USER_NOT_FOUND","INVALID_REFRESH_TOKEN"].includes(e.code))clear();throw e}
 ses.refresh=b.refresh_token;LS.set("hy-session",ses);tok={v:b.id_token,exp:Date.now()+(+b.expires_in-60)*1e3};return tok.v;
}
const authed=async(url,opt={})=>call(url,{...opt,headers:{...opt.headers,Authorization:"Bearer "+await token()}});
/* Değişiklikler tek tek (ekle/çıkar) gönderilir; böylece iki cihaz birbirinin listesini ezmez.
   Gönderilemeyenler kuyrukta kalır, sonraki açılışta yeniden denenir. */
function flush(){return flushing||(flushing=(async()=>{
 let q;while(ses&&(q=LS.get("hy-queue",[])).length){
  const n=Math.min(q.length,100);
  const writes=q.slice(0,n).map(o=>({transform:{document:doc(),fieldTransforms:[{fieldPath:o.f,[o.add?"appendMissingElements":"removeAllFromArray"]:{values:o.k.map(k=>({stringValue:k}))}}]}}));
  await authed(API+root()+":commit",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({writes})});
  LS.set("hy-queue",LS.get("hy-queue",[]).slice(n));
 }})().finally(()=>{flushing=null}))}
async function pull(){
 let d;try{d=await authed(API+doc())}catch(e){if(e.status!==404)throw e;d={}}
 if(!ses||LS.get("hy-queue",[]).length)return; /* bu arada yeni işaret kondu; sonraki eşitlemede alınır */
 FIELDS.forEach(f=>{sets[f].clear();((((d.fields||{})[f]||{}).arrayValue||{}).values||[]).forEach(v=>sets[f].add(v.stringValue))});store();changed();
}
const sync=async()=>{await flush();await pull()};
async function enter(op,email,password){
 begin(await auth(op,{email,password,returnSecureToken:true}));
 LS.set("hy-queue",FIELDS.filter(f=>sets[f].size).map(f=>({f,add:true,k:[...sets[f]]}))); /* bu cihazdaki işaretler profile eklenir */
 changed();await sync();
}
return{
 async init(){try{const c=await(await fetch("config.json",{cache:"no-store"})).json();if(c.apiKey&&c.projectId)cfg=c}catch(e){}if(cfg&&ses)await sync().catch(e=>console.warn("Eşitleme:",e.message));changed()},
 onChange(f){listeners.push(f)},
 get ready(){return!!cfg},get email(){return cfg&&ses?ses.email:null},
 has:(f,k)=>sets[f].has(k),count:f=>sets[f].size,
 toggle(f,k,on=!sets[f].has(k)){
  if(on===sets[f].has(k))return;sets[f][on?"add":"delete"](k);store();
  if(ses){LS.set("hy-queue",[...LS.get("hy-queue",[]),{f,add:on,k:[k]}]);if(cfg)flush().catch(e=>console.warn("Kayıt bekliyor:",e.message))}
  changed();
 },
 signIn:(e,p)=>enter("signInWithPassword",e,p),signUp:(e,p)=>enter("signUp",e,p),
 reset:email=>auth("sendOobCode",{requestType:"PASSWORD_RESET",email}),
 async signOut(){await flush().catch(()=>{});clear()},
 async remove(password){const b=await auth("signInWithPassword",{email:ses.email,password,returnSecureToken:true});begin(b);LS.del("hy-queue");
  await authed(API+doc(),{method:"DELETE"});await auth("delete",{idToken:b.idToken});clear()}
};
})();
