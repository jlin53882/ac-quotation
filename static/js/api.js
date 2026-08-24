/* api.js - fetch helper */
var API_TOKEN=localStorage.getItem('qte_token')||'';
function api(method,path,body){
  var opts={method:method,headers:{'Content-Type':'application/json'}};
  if(API_TOKEN)opts.headers['Authorization']='Bearer '+API_TOKEN;
  if(body)opts.body=JSON.stringify(body);
  return fetch(path,opts).then(function(r){
    if(r.status===401){window.location.href='/login.html';return Promise.reject('未登入');}
    if(!r.ok) return r.json().then(function(e){throw new Error(e.detail||r.statusText);});
    return r.json();
  });
}
