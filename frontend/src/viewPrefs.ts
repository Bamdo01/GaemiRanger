import { useSyncExternalStore } from 'react';

// 화면 설정 (기기에 저장, 서버 데이터는 바꾸지 않는다).
// liveOnly: 지켜보기(가상) 팀과 가상 거래를 화면에서 숨기고 실전 팀·실전 거래만 보인다. 기본 켜짐.
const KEY = 'view.liveOnly';
const EVT = 'view-prefs';

const read = () => {
  try {
    return window.localStorage.getItem(KEY) !== '0';
  } catch {
    return true;
  }
};

const subscribe = (cb: () => void) => {
  window.addEventListener(EVT, cb);
  window.addEventListener('storage', cb);
  return () => {
    window.removeEventListener(EVT, cb);
    window.removeEventListener('storage', cb);
  };
};

export function useLiveOnly(): [boolean, (v: boolean) => void] {
  const v = useSyncExternalStore(subscribe, read, () => true);
  const set = (next: boolean) => {
    try {
      window.localStorage.setItem(KEY, next ? '1' : '0');
    } catch {
      /* 저장소를 못 쓰면 이번 방문 동안만 */
    }
    window.dispatchEvent(new Event(EVT));
  };
  return [v, set];
}
