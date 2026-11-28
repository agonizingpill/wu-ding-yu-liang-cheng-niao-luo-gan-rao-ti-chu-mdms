export const ROLES = Object.freeze({operator: '作业员', reviewer: '复核员', viewer: '只读访客'});
export const COMPUTE_STATES = Object.freeze({queued: '排队中', ready: '已计算', rejected: '计算被拒绝', superseded: '已失效'});
export const WINDOW_STATES = Object.freeze({已登记: '已登记', 待判: '待判（缺一路，等三路复核）', 脉冲排除: '脉冲排除', 人工保留: '人工保留'});
export function session() {
  try { return JSON.parse(sessionStorage.getItem('session')); } catch { return null; }
}
export function setSession(value) {
  if (value) sessionStorage.setItem('session', JSON.stringify(value));
  else sessionStorage.removeItem('session');
}
export const evidence = {
  get: () => sessionStorage.getItem('latest-computation') || '',
  save: token => sessionStorage.setItem('latest-computation', token)
};
