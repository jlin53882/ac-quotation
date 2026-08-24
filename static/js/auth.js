/* auth.js - 登入狀態檢查 + 登出 */
(function(){
  if(!API_TOKEN){window.location.href='/login.html';return;}
  api('GET','/api/auth/me').then(function(d){
    document.getElementById('userDisplay').textContent=d.user.display_name||d.user.username;
  }).catch(function(){window.location.href='/login.html';});
})();
function doLogout(){
  api('POST','/api/auth/logout').then(function(){localStorage.removeItem('qte_token');window.location.href='/login.html';});
}
