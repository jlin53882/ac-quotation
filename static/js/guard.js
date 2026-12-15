// 離開頁面守衛：獨立模組，避免頁面 import app.js 造成入口被載入兩次
const state = { fn: null };
export const setLeaveGuard = (fn) => { state.fn = fn; };
export const getLeaveGuard = () => state.fn;
