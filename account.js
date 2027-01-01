/* Kullanıcı hesabı: Supabase Auth + Postgres (REST, ek kütüphane yok).
   Favori ve okundu bilgisi girişte kullanıcının profilinde (marks tablosu), girişsizken bu tarayıcıda durur.
   Parola bu sitede saklanmaz; doğrudan Supabase'e gider. */
const Account=(()=>{
const LS={get(k,d){try{return JSON.parse(localStorage.getItem(k))??d}catch(e){return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v))}catch(e){}},del(k){try{localStorage.removeItem(k)}catch(e){}}};
const FIELDS=["favs","read"];
let cfg=null,ses=LS.get("hy-session",null),tok=null,flushing=null,refreshing=null;
/* Supabase e-posta ister; yalın kullanıcı adı bu alan adıyla tamamlanır (bu adrese posta gönderilmez). */
const DOMAIN="@ertsolution.github.io";
const toEmail=u=>{u=u.trim();if(u.includes("@"))return u;u=u.toLowerCase();if(!/^[a-z0-9][a-z0-9._-]{2,29}$/.test(u))throw new Error("Kullanıcı adı 3-30 karakter olmalı; Türkçe harf ve boşluk içeremez.");return u+DOMAIN};
const sets=Object.fromEntries(FIELDS.map(f=>[f,new Set(LS.get("hy-"+f,[]))]));
const listeners=[];
const changed=()=>listeners.forEach(f=>f());
const store=()=>FIELDS.forEach(f=>LS.set("hy-"+f,[...sets[f]]));
const ERR={user_already_exists:"Bu adla zaten bir hesap var.",email_exists:"Bu adla zaten bir hesap var.",invalid_credentials:"Kullanıcı adı veya parola hatalı.",email_not_confirmed:"Önce e-postana gelen doğrulama bağlantısını aç.",email_address_invalid:"E-posta adresi geçersiz.",validation_failed:"E-posta veya parola geçersiz.",weak_password:"Parola yeterince güçlü değil (en az 6 karakter).",same_password:"Yeni parola eskisiyle aynı olamaz.",over_request_rate_limit:"Çok fazla deneme yapıldı. Biraz sonra yeniden dene.",over_email_send_rate_limit:"Çok fazla e-posta istendi. Biraz sonra yeniden dene.",user_banned:"Bu hesap kapatılmış.",signup_disabled:"Yeni hesap açma kapalı.",email_provider_disabled:"E-posta ile giriş bu projede açılmamış."};
async function call(path,{method="POST",body,token,headers}={}){
 let r;try{r=await fetch(cfg.supabaseUrl+path,{method,headers:{apikey:cfg.supabaseKey,"Content-Type":"application/json",...(token?{Authorization:"Bearer "+token}:{}),...headers},body:body&&JSON.stringify(body)})}
 catch(e){throw new Error("Bağlantı kurulamadı. İnternetini kontrol edip yeniden dene.")}
 const b=await r.json().catch(()=>null);
 if(!r.ok){const m=b&&(b.error_code||b.code)||r.status;throw Object.assign(new Error(ERR[m]||"İşlem tamamlanamadı ("+m+")."),{code:m,status:r.status})}
 return b;
}
const auth=(op,body,o={})=>call("/auth/v1/"+op,{body,...o});
const back=()=>"redirect_to="+encodeURIComponent(location.origin+location.pathname);
function begin(b){ses={uid:b.user.id,email:b.user.email,refresh:b.refresh_token};tok={v:b.access_token,exp:Date.now()+(b.expires_in-60)*1e3};LS.set("hy-session",ses)}
function clear(){ses=tok=null;["hy-session","hy-queue"].forEach(LS.del);FIELDS.forEach(f=>{sets[f].clear();LS.del("hy-"+f)});changed()}
function token(){
 if(tok&&Date.now()<tok.exp)return Promise.resolve(tok.v);
 return refreshing||(refreshing=(async()=>{
  const l=LS.get("hy-session",null);if(l&&l.uid==ses.uid)ses=l; /* başka sekme yenilemiş olabilir */
  try{begin(await auth("token?grant_type=refresh_token",{refresh_token:ses.refresh}))}
  catch(e){if(e.status>=400&&e.status<500&&e.status!=429)clear();throw e}
  return tok.v;
 })().finally(()=>{refreshing=null}));
}
const rest=async(path,o)=>call("/rest/v1/"+path,{...o,token:await token()});
/* Değişiklikler tek tek (ekle/çıkar) gönderilir; böylece iki cihaz birbirinin listesini ezmez.
   Gönderilemeyenler kuyrukta kalır, sonraki açılışta yeniden denenir. */
function flush(){return flushing||(flushing=(async()=>{
 let q;while(ses&&(q=LS.get("hy-queue",[])).length){
  const o=q[0];
  if(o.add)await rest("marks?on_conflict=user_id,kind,url",{body:o.k.map(url=>({kind:o.f,url})),headers:{Prefer:"resolution=ignore-duplicates,return=minimal"}});
  else for(const k of o.k)await rest(`marks?kind=eq.${o.f}&url=eq.${encodeURIComponent(k)}`,{method:"DELETE"});
  LS.set("hy-queue",LS.get("hy-queue",[]).slice(1));
 }})().finally(()=>{flushing=null}))}
async function pull(){
 const all=[];for(let n=0;;n+=1000){const p=await rest(`marks?select=kind,url&order=kind,url&limit=1000&offset=${n}`,{method:"GET"});all.push(...p);if(p.length<1000)break}
 if(!ses||LS.get("hy-queue",[]).length)return; /* bu arada yeni işaret kondu; sonraki eşitlemede alınır */
 FIELDS.forEach(f=>sets[f].clear());all.forEach(m=>sets[m.kind]&&sets[m.kind].add(m.url));store();changed();
}
const sync=async()=>{await flush();await pull()};
async function enter(b){
 begin(b);
 LS.set("hy-queue",FIELDS.filter(f=>sets[f].size).map(f=>({f,add:true,k:[...sets[f]]}))); /* bu cihazdaki işaretler profile eklenir */
 changed();await sync();
}
/* E-postadaki doğrulama veya parola sıfırlama bağlantısından dönüş */
async function fromLink(){
 const h=new URLSearchParams(location.hash.slice(1)),t=h.get("access_token"),type=h.get("type");
 if(h.get("error_code")){history.replaceState(null,"",location.pathname);return{view:"in",msg:"Bağlantının süresi dolmuş veya geçersiz. Yeniden iste."}}
 if(!t||!["recovery","signup"].includes(type))return null;
 history.replaceState(null,"",location.pathname);
 const user=await call("/auth/v1/user",{method:"GET",token:t});
 await enter({access_token:t,refresh_token:h.get("refresh_token"),expires_in:+h.get("expires_in")||3600,user});
 return type=="recovery"?{view:"new"}:null;
}
return{
 async init(){
  try{const c=await(await fetch("config.json",{cache:"no-store"})).json();if(/^https:\/\//.test(c.supabaseUrl)&&c.supabaseKey)cfg={...c,supabaseUrl:c.supabaseUrl.replace(/\/+$/,"")}}catch(e){}
  let v=null;
  if(cfg)try{v=await fromLink();if(!v&&ses)await sync()}catch(e){console.warn("Eşitleme:",e.message)}
  changed();return v;
 },
 onChange(f){listeners.push(f)},
 get ready(){return!!cfg},get email(){return cfg&&ses?ses.email.replace(DOMAIN,""):null},
 has:(f,k)=>sets[f].has(k),count:f=>sets[f].size,
 toggle(f,k,on=!sets[f].has(k)){
  if(on===sets[f].has(k))return;sets[f][on?"add":"delete"](k);store();
  if(ses){LS.set("hy-queue",[...LS.get("hy-queue",[]),{f,add:on,k:[k]}]);if(cfg)flush().catch(e=>console.warn("Kayıt bekliyor:",e.message))}
  changed();
 },
 signIn:async(user,password)=>enter(await auth("token?grant_type=password",{email:toEmail(user),password})),
 /* false: önce e-posta doğrulanmalı */
 async signUp(user,password){const b=await auth("signup?"+back(),{email:toEmail(user),password});if(!b.access_token)return false;await enter(b);return true},
 async reset(user){if(!user.includes("@"))throw new Error("Kullanıcı adıyla açılan hesapta e-posta yok; parola yalnızca giriş yapılmışken değiştirilebilir.");return auth("recover?"+back(),{email:user.trim()})},
 newPassword:async password=>auth("user",{password},{method:"PUT",token:await token()}),
 async signOut(){await flush().catch(()=>{});try{await auth("logout?scope=local",{},{token:await token()})}catch(e){}clear()},
 async remove(password){begin(await auth("token?grant_type=password",{email:ses.email,password}));await rest("rpc/delete_account",{body:{}});clear()}
};
})();
