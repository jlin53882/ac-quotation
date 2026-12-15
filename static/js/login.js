const f = document.getElementById('f'), err = document.getElementById('err');
f.addEventListener('submit', async (e) => {
  e.preventDefault();
  err.classList.add('hidden');
  const fd = new FormData(f);
  try {
    const r = await fetch('/api/auth/login', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: fd.get('username'), password: fd.get('password') }),
    });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || '登入失敗');
    localStorage.setItem('token', j.token);
    localStorage.setItem('user', JSON.stringify(j.user));
    if (j.weak_password) localStorage.setItem('weak', '1'); else localStorage.removeItem('weak');
    location.href = j.user.role === 'tech' ? '/#/tech' : '/';
  } catch (ex) {
    err.textContent = ex.message; err.classList.remove('hidden');
  }
});
