import { StrictMode, Suspense, lazy } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';
import './styles.css';

const CreatePage = lazy(() => import('./pages/CreatePage'));
const ArPage = lazy(() => import('./pages/ArPage'));

function Home() {
  return (
    <div className="home">
      <h1>AR Avatar Summoner</h1>
      <p>PCでキャラクターを作って、スマホで現実世界に召喚。</p>
      <div className="row">
        <Link className="btn primary" to="/create">PC：キャラクターを作る</Link>
        <Link className="btn" to="/ar">スマホ：召喚する</Link>
      </div>
    </div>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Suspense fallback={<div className="page-center">読み込み中…</div>}>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/create" element={<CreatePage />} />
          <Route path="/ar" element={<ArPage />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  </StrictMode>,
);
