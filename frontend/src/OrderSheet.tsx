import { useEffect, useState } from 'react';
import { api, post, refreshAll, useServer } from './api';
import { tickOf } from './data';
import { fmt, fmt2 } from './lib';
import { usePortfolio } from './portfolio';
import { useMarket } from './hooks';
import type { Sv } from './TossStock';
import { Modal } from './ui';

// 주문 창 (2026-12-03, 토스처럼 아래에서 올라오는 창). 국내·미국이 같은 모양: 구매/판매 → 가격 → 수량 → 확인 → 접수.
// 여기서 하는 검사는 안내용이다. 한도·호가 단위·장 시간은 서버가 다시 검사하고, 거절 이유를 그대로 보여 준다.
const US_BAND = 5; // 현재가에서 이 % 넘게 벗어난 미국 지정가는 서버가 거절한다 (usorders.BAND_PCT)

type Buyable = { usd: number; qty: number; fx: number };

export default function OrderSheet({ sv, side: initSide, initPrice, heldQty, real, onClose }: { sv: Sv; side: 'buy' | 'sell'; initPrice: number; heldQty: number; real: boolean; onClose: () => void }) {
  const kr = sv.market === 'kr';
  const { status } = useServer();
  const { stocks } = useMarket();
  const cashKrw = usePortfolio(stocks, 'kis').cash;
  const orderLimit = status.kis?.limits?.orderLimit ?? 3_000_000;
  const [side, setSide] = useState(initSide);
  const [kind, setKind] = useState<'limit' | 'market'>('limit');
  const [price, setPrice] = useState(String(initPrice || sv.price));
  const [qty, setQty] = useState('1');
  const [step, setStep] = useState<'form' | 'confirm' | 'done'>('form');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [bp, setBp] = useState<Buyable | null>(null);
  useEffect(() => {
    if (kr || side !== 'buy') return;
    let off = false;
    api<Buyable>(`/api/us/${encodeURIComponent(sv.code)}/buyable?price=${sv.price}`)
      .then((b) => !off && setBp(b))
      .catch(() => !off && setBp(null));
    return () => {
      off = true;
    };
  }, [kr, side, sv.code, sv.price]);

  const p = kr && kind === 'market' ? sv.price : Number(price) || 0;
  const q = Math.floor(Number(qty) || 0);
  const amount = p * q;
  const fx = kr ? 1 : sv.fx || bp?.fx || 0;
  const amountKrw = kr ? amount : amount * fx;
  const money = (n: number) => (kr ? `${fmt(n)}원` : `$${fmt2(n)}`);
  const buyCap = kr ? Math.min(cashKrw, orderLimit) : Math.min(bp?.usd ?? 0, fx ? orderLimit / fx : 0);
  const maxQty = side === 'buy' ? (p ? Math.floor(buyCap / p) : 0) : heldQty;
  const step1 = kr ? tickOf(p || sv.price) : 0.01;
  const word = side === 'buy' ? '구매' : '판매';

  const problem = (() => {
    if (q < 1) return '수량을 1주 이상 넣어 주세요';
    if (!p) return '가격을 넣어 주세요';
    if (kr && kind === 'limit' && p % tickOf(p)) return `호가 단위(${fmt(tickOf(p))}원)에 맞지 않습니다`;
    if (kr && kind === 'limit' && sv.upper && (p > sv.upper || p < (sv.lower ?? 0))) return `상한가 ${fmt(sv.upper)} ~ 하한가 ${fmt(sv.lower ?? 0)} 사이만 됩니다`;
    if (!kr && Math.abs(Math.round(p * 100) - p * 100) > 1e-6 && p >= 1) return '가격은 0.01달러 단위입니다';
    if (!kr && sv.price && Math.abs(p / sv.price - 1) * 100 > US_BAND) return `현재가에서 ${US_BAND}% 넘게 벗어난 가격은 안 됩니다`;
    if (side === 'sell' && q > heldQty) return `팔 수 있는 수량은 ${fmt(heldQty)}주입니다`;
    if (side === 'buy' && !kr && bp && amount > bp.usd) return `주문가능금액 ${money(bp.usd)}이 모자랍니다`;
    if (side === 'buy' && kr && amount > cashKrw) return `주문가능금액 ${fmt(cashKrw)}원이 모자랍니다`;
    if (amountKrw > orderLimit) return `1회 주문 한도 ${fmt(orderLimit)}원을 넘습니다`;
    return '';
  })();

  const submit = async () => {
    setBusy(true);
    setMsg('');
    try {
      const r = kr ? await post<{ orderNo?: string }>('/api/orders', { code: sv.code, side, kind, price: kind === 'market' ? 0 : p, qty: q }) : await post<{ orderNo?: string }>('/api/us/orders', { symbol: sv.code, side, price: p, qty: q });
      setStep('done');
      setMsg(r.orderNo ? `접수됐습니다 · 주문번호 ${r.orderNo}` : '접수됐습니다');
      refreshAll();
    } catch (e) {
      setStep('form');
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={`${sv.name} ${word}`} onClose={onClose} busy={busy}>
      {step === 'done' ? (
        <div className="os">
          <p className="o-ok">{msg}</p>
          <button type="button" className="btn pri os-main" onClick={onClose}>확인</button>
        </div>
      ) : step === 'confirm' ? (
        <div className="os">
          <dl className="sheet-dl">
            <div><dt>종목</dt><dd>{sv.name}</dd></div>
            <div><dt>구분</dt><dd className={side === 'buy' ? 'up' : 'dn'}>{word} · {kr && kind === 'market' ? '시장가' : '지정가'}</dd></div>
            <div><dt>가격</dt><dd>{kr && kind === 'market' ? '시장가' : money(p)}</dd></div>
            <div><dt>수량</dt><dd>{fmt(q)}주</dd></div>
            <div><dt>합계</dt><dd><b>{money(amount)}</b>{!kr && fx ? ` (약 ${fmt(amountKrw)}원)` : ''}</dd></div>
          </dl>
          {real && <p className="o-warn">실전 계좌 · 진짜 돈으로 주문됩니다</p>}
          {msg && <p className="o-warn">{msg}</p>}
          <div className="os-btns">
            <button type="button" className="btn" disabled={busy} onClick={() => setStep('form')}>고치기</button>
            <button type="button" className={`btn pri os-go ${side}`} disabled={busy} onClick={submit}>{busy ? '보내는 중…' : `${word}하기`}</button>
          </div>
        </div>
      ) : (
        <div className="os">
          <div className="seg os-side" role="group" aria-label="구매 또는 판매">
            <button type="button" aria-pressed={side === 'buy'} onClick={() => setSide('buy')}>구매</button>
            <button type="button" aria-pressed={side === 'sell'} onClick={() => setSide('sell')}>판매</button>
          </div>
          {kr && (
            <div className="seg os-kind" role="group" aria-label="주문 방식">
              <button type="button" aria-pressed={kind === 'limit'} onClick={() => setKind('limit')}>지정가</button>
              <button type="button" aria-pressed={kind === 'market'} disabled={status.kis?.limits?.allowMarket === false} onClick={() => setKind('market')}>시장가</button>
            </div>
          )}
          {!(kr && kind === 'market') && (
            <label className="os-field">
              <span>{word} 가격{kr ? '' : ' (달러)'}</span>
              <span className="os-step">
                <button type="button" aria-label="한 단계 내리기" onClick={() => setPrice(String(Math.max(step1, +(p - step1).toFixed(4))))}>−</button>
                <input className="in big" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value.replace(/[^0-9.]/g, ''))} />
                <button type="button" aria-label="한 단계 올리기" onClick={() => setPrice(String(+(p + step1).toFixed(4)))}>＋</button>
              </span>
              <span className="os-hint"><button type="button" className="link" onClick={() => setPrice(String(sv.price))}>현재가 {money(sv.price)}</button></span>
            </label>
          )}
          <label className="os-field">
            <span>{word} 수량</span>
            <span className="os-step">
              <button type="button" aria-label="수량 줄이기" onClick={() => setQty(String(Math.max(1, q - 1)))}>−</button>
              <input className="in big" inputMode="numeric" value={qty} onChange={(e) => setQty(e.target.value.replace(/[^0-9]/g, ''))} />
              <button type="button" aria-label="수량 늘리기" onClick={() => setQty(String(q + 1))}>＋</button>
            </span>
            <span className="os-quick">
              {[10, 25, 50, 100].map((r) => (
                <button key={r} type="button" disabled={maxQty < 1} onClick={() => setQty(String(Math.max(1, Math.floor((maxQty * r) / 100))))}>{r === 100 ? '최대' : `${r}%`}</button>
              ))}
            </span>
          </label>
          <dl className="sheet-dl os-sum">
            <div><dt>합계</dt><dd><b>{money(amount)}</b>{!kr && fx && amount ? ` (약 ${fmt(amountKrw)}원)` : ''}</dd></div>
            <div><dt>{side === 'buy' ? '주문가능' : '판매가능'}</dt><dd>{side === 'buy' ? (kr ? `${fmt(cashKrw)}원` : bp ? `${money(bp.usd)}` : '확인 중') : `${fmt(heldQty)}주`}</dd></div>
          </dl>
          {(problem || msg) && <p className="o-warn">{problem || msg}</p>}
          <button type="button" className={`btn pri os-main ${side}`} disabled={!!problem} onClick={() => { setMsg(''); setStep('confirm'); }}>
            {word}하기
          </button>
        </div>
      )}
    </Modal>
  );
}
