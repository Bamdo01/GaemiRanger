export const NO_GAME_KEY = 'gaemi.noGame';
/** 넓은 화면(마우스·키보드)이고 게임을 끄지 않았으면 처음 화면을 게임으로 한다. 폰은 그대로 */
export function wantsGame(): boolean {
  if (typeof window === 'undefined') return false;
  if (localStorage.getItem(NO_GAME_KEY)) return false;
  return window.matchMedia('(min-width: 1024px) and (pointer: fine)').matches;
}
