import { lazy, StrictMode, Suspense, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { HashRouter } from 'react-router-dom';
import App from './App';
import { wantsGame } from './game/prefs';
import { ServerProvider, StreamProvider } from './api';
import './styles.css';
import './mobile.css';
import './company.css';
import './toss.css';

// GitHub Pages 는 새로고침하면 하위 주소를 못 찾으므로 HashRouter (#/market) 를 쓴다.
// #/game 은 넓은 화면 전용 게임 화면이다 (폰은 그대로 웹앱). 게임 안 컴퓨터가 웹앱을 창으로 연다.
// 폰·좁은 화면에서 #/game 을 열면 웹앱으로 돌려보낸다
if (location.hash.startsWith('#/game') && window.innerWidth < 900) location.replace('#/market');
if ((location.hash === '' || location.hash === '#' || location.hash === '#/') && wantsGame()) location.replace('#/game');

const GamePage = lazy(() => import('./GamePage')); // 게임 화면 엔진은 게임을 열 때만 받는다

function Root() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const f = () => setHash(location.hash);
    window.addEventListener('hashchange', f);
    return () => window.removeEventListener('hashchange', f);
  }, []);
  return (
    <ServerProvider>
      <StreamProvider>
        {hash.startsWith('#/game') ? (
          <Suspense fallback={null}>
            <GamePage />
          </Suspense>
        ) : (
          <HashRouter>
            <App />
          </HashRouter>
        )}
      </StreamProvider>
    </ServerProvider>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
