// Every Frequency Domain node: lib/frequencyNodes.ts says what each one is called and can be set to.
import { memo, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Handle, Position, type NodeProps, useReactFlow, useEdges } from 'reactflow';
import type { CustomNodeData } from '../../types';
import { abs } from '../../lib/api';
import { FREQUENCY_NODES, usedSettings, type FrequencySetting } from '../../lib/frequencyNodes';
import { defaultParams } from '../../lib/nodeDefaults';
import Modal from '../common/Modal';
import { useNodeStatus } from '../../hooks/useNodeStatus';
import { SettingsSlidersIcon } from './SettingsSlidersIcon';

type Size = { w: number; h: number };
type Params = Record<string, unknown>;
const ZOOMS = [1, 2, 4];
const FIELD = 'nodrag w-full bg-gray-900 rounded border border-gray-700 p-2 text-white outline-none focus:border-lime-500';

/** A typed number as a number; anything else as it is, for the server to refuse in words. */
const typed = (value: unknown) =>
  typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value)) ? Number(value) : value;

const points = (value: unknown) => (Array.isArray(value) ? value : []) as unknown[][];

function shown(setting: FrequencySetting, value: unknown): string {
  if (setting.kind === 'select') return setting.options.find(([v]) => v === value)?.[1] ?? String(value);
  if (setting.kind === 'points') return points(value).map(([u, v]) => `(${u}, ${v})`).join(' ') || 'none';
  return String(value);
}

/** The value as it is stored and sent. */
function stored(setting: FrequencySetting | undefined, value: unknown): unknown {
  if (setting?.kind === 'number') return typed(value);
  if (setting?.kind === 'points') return points(value).map((point) => point.map(typed));
  return value;
}

/** Rows of u and v. Every change makes a new list: undo keeps references to the old one. */
function PointList({ label, max, value, onChange }: { label: string; max: number; value: unknown; onChange: (value: unknown) => void }) {
  const list = points(value);
  return (
    <fieldset>
      <legend className="mb-1 font-bold text-gray-400 uppercase text-[11px] tracking-wider">{label}</legend>
      <div className="nowheel max-h-44 space-y-1 overflow-y-auto">
        {list.map((point, row) => (
          <div key={row} className="flex items-center gap-1">
            {[0, 1].map((axis) => (
              <input
                key={axis} type="number" step="any" className={FIELD} aria-label={`${'uv'[axis]} of point ${row + 1}`}
                placeholder={'uv'[axis]} value={String(point[axis] ?? '')} onKeyDown={(e) => e.stopPropagation()}
                onChange={(e) => onChange(list.map((p, i) => (i === row ? p.map((old, a) => (a === axis ? e.target.value : old)) : p)))}
              />
            ))}
            <button type="button" aria-label={`Remove point ${row + 1}`} onClick={() => onChange(list.filter((_, i) => i !== row))} className="rounded px-2 py-2 text-gray-400 hover:text-red-400">✕</button>
          </div>
        ))}
      </div>
      <button type="button" disabled={list.length >= max} onClick={() => onChange([...list, ['', '']])} className="mt-1 rounded border border-gray-700 px-2 py-1 text-lime-400 hover:border-lime-500 disabled:opacity-50">
        + Add point
      </button>
    </fieldset>
  );
}

/** The control of one setting in the node's dialog. */
function Field({ setting, value, onChange }: { setting: FrequencySetting; value: unknown; onChange: (value: unknown) => void }) {
  if (setting.kind === 'points') return <PointList label={setting.label} max={setting.max} value={value} onChange={onChange} />;
  const title = <span className="block mb-1 font-bold text-gray-400 uppercase text-[11px] tracking-wider">{setting.label}</span>;
  return (
    <label className="block">
      {title}
      {setting.kind === 'select' ? (
        <select className={FIELD} value={String(value)} onKeyDown={(e) => e.stopPropagation()} onChange={(e) => onChange(e.target.value)}>
          {setting.options.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
        </select>
      ) : (
        <input
          type="number" step="any" className={FIELD} value={String(value ?? '')}
          onKeyDown={(e) => e.stopPropagation()} onChange={(e) => onChange(e.target.value)}
        />
      )}
    </label>
  );
}

/** One axis of a spectrum `length` pixels long (0 at pixel floor(length / 2)), seen at `zoom` around 0. */
function axis(length: number, zoom: number, labelsPerSide: number) {
  const half = Math.floor(length / 2);
  const shown = length / zoom;
  // The first picture pixel in view. The middle of the 0 pixel stays where it is at every zoom.
  const start = (half + 0.5) * (1 - 1 / zoom);
  const rough = Math.max(shown / 2 / labelsPerSide, 1);
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= rough)!;
  const ticks = [];
  for (let value = Math.ceil((start - half) / step) * step; value + half + 0.5 <= start + shown; value += step) {
    const at = ((value + half + 0.5 - start) / shown) * 100;
    if (value === 0 || (at > 6 && at < 94)) ticks.push({ value, at }); // a label at the very end would be cut
  }
  /** u or v at `fraction` of the way along the picture on screen. */
  const read = (fraction: number) => Math.min(length - 1, Math.max(0, Math.floor(start + fraction * shown))) - half;
  // In percent of the box: where 0 is, and where the enlarged picture starts.
  return { ticks, read, zero: ((half + 0.5) / length) * 100, offset: (-start / shown) * 100 };
}

/** A spectrum with its axes: u to the right, v down, both in pixels from the centre. */
function SpectrumPicture({ src, size, maxWidth, zoom = 1, labelsPerSide = 2.5 }: {
  src: string; size: Size; maxWidth: string; zoom?: number; labelsPerSide?: number;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [boxWidth, setBoxWidth] = useState(0);
  const [point, setPoint] = useState<{ zoom: number; u: number; v: number } | null>(null);
  const across = axis(size.w, zoom, labelsPerSide);
  const down = axis(size.h, zoom, labelsPerSide);
  // Numbers read at another zoom belong to another spot.
  const shownPoint = point?.zoom === zoom ? point : null;

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setBoxWidth(entry.contentRect.width));
    observer.observe(box.current!);
    return () => observer.disconnect();
  }, []);

  const read = (e: React.PointerEvent<HTMLDivElement>) => {
    // The box on screen, so the canvas zoom and the larger view need nothing of their own.
    const rect = e.currentTarget.getBoundingClientRect();
    setPoint({ zoom, u: across.read((e.clientX - rect.left) / rect.width), v: down.read((e.clientY - rect.top) / rect.height) });
  };

  return (
    <div className="mx-auto text-[10px] font-semibold leading-none text-gray-400" style={{ width: `min(100%, ${maxWidth})` }}>
      <div className="grid grid-cols-[2rem_minmax(0,1fr)]">
        <div className="relative" aria-hidden="true">
          {down.ticks.map((t) => (
            <span key={t.value} className="absolute right-1.5 -translate-y-1/2" style={{ top: `${t.at}%` }}>{t.value}</span>
          ))}
        </div>
        <div
          ref={box}
          className="nodrag relative cursor-crosshair touch-none"
          style={{ aspectRatio: `${size.w} / ${size.h}` }}
          onPointerMove={read}
          onPointerDown={read}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setPoint(null); }}
        >
          <div className="absolute inset-0 overflow-hidden">
            <img src={src} alt="Fourier spectrum" draggable={false} className="absolute max-w-none"
              style={{
                width: `${zoom * 100}%`, height: `${zoom * 100}%`, left: `${across.offset}%`, top: `${down.offset}%`,
                // Sharp when enlarged; a large picture shown small must not lose single bright points.
                imageRendering: boxWidth * zoom > size.w ? 'pixelated' : 'auto',
              }}
            />
          </div>
          <svg className="pointer-events-none absolute inset-0 h-full w-full overflow-visible" aria-hidden="true">
            {/* faint, so that a bright point on an axis still shows */}
            <g stroke="#a3e635" strokeOpacity="0.45" strokeDasharray="3 4">
              <line x1={`${across.zero}%`} x2={`${across.zero}%`} y1="0" y2="100%" />
              <line x1="0" x2="100%" y1={`${down.zero}%`} y2={`${down.zero}%`} />
            </g>
            <g stroke="#a3e635" strokeWidth="1.5">
              {across.ticks.map((t) => <line key={t.value} x1={`${t.at}%`} x2={`${t.at}%`} y1="100%" y2="96%" />)}
              {down.ticks.map((t) => <line key={t.value} y1={`${t.at}%`} y2={`${t.at}%`} x1="0" x2="4%" />)}
            </g>
          </svg>
        </div>
        <div className="pt-1 text-lime-400" aria-hidden="true">u→ v↓</div>
        <div className="relative h-4" aria-hidden="true">
          {across.ticks.map((t) => (
            <span key={t.value} className="absolute top-1 -translate-x-1/2" style={{ left: `${t.at}%` }}>{t.value}</span>
          ))}
        </div>
      </div>
      <p className="mt-1.5 text-center font-mono text-xs text-gray-300">
        {shownPoint ? `u = ${shownPoint.u}, v = ${shownPoint.v}` : 'Point at the picture to read u, v'}
      </p>
    </div>
  );
}

/** The spectrum over the whole window. In a portal: inside the canvas, "fixed" would follow its zoom. */
function LargerView({ title, src, size, onClose }: { title: string; src: string; size: Size; onClose: () => void }) {
  // One noise peak is one pixel of the picture: zooming on the centre makes it big enough to find.
  const [zoom, setZoom] = useState(1);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return createPortal(
    <div
      role="dialog" aria-modal="true" aria-label={title}
      className="nodrag nopan nowheel nokey fixed inset-0 z-[1000] flex items-center justify-center bg-black/80 p-3"
      onClick={(e) => { e.stopPropagation(); if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="max-h-full w-full max-w-[min(96vw,1100px)] overflow-auto rounded-xl border border-gray-700 bg-gray-900 p-3">
        <div className="mb-2 flex flex-wrap items-center gap-2 text-sm font-semibold text-gray-100">
          <span className="mr-auto">{title} · {size.w} x {size.h}</span>
          <div role="group" aria-label="Zoom" className="flex gap-1 max-sm:order-1 max-sm:w-full">
            {ZOOMS.map((level) => (
              <button
                key={level} type="button" autoFocus={level === 1} aria-pressed={zoom === level} onClick={() => setZoom(level)}
                className={`min-h-8 min-w-10 rounded border text-xs ${zoom === level ? 'border-lime-500 bg-lime-700 text-white' : 'border-gray-700 text-gray-300 hover:border-lime-500'}`}
              >
                {level}x
              </button>
            ))}
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="min-h-8 min-w-8 rounded text-gray-300 hover:text-white">✕</button>
        </div>
        <SpectrumPicture src={src} size={size} zoom={zoom} labelsPerSide={4} maxWidth={`calc(2rem + ${(75 * size.w) / size.h}vh)`} />
      </div>
    </div>,
    document.body,
  );
}

const FrequencyNode = memo(({ id, type, data, selected }: NodeProps<CustomNodeData>) => {
  const rf = useReactFlow();
  const edges = useEdges();
  const spec = FREQUENCY_NODES[type];

  const [open, setOpen] = useState(false);
  const [larger, setLarger] = useState(false);
  const { isRunning, isSuccess, isFault, statusDot } = useNodeStatus(data);
  const isConnected = edges.some((e) => e.target === id);
  const wired = (handle: string) => edges.some((e) => e.target === id && e.targetHandle === handle);

  const params: Params = { ...defaultParams(type), ...(data?.payload?.params as Params | undefined) };
  const [form, setForm] = useState(params);

  const url = data?.payload?.result_image_url as string | undefined;
  const resized = data?.payload?.resized_from as [number, number] | undefined;
  const src = url ? abs(url) : undefined;
  // The picture's own size, kept with the address it was read from.
  const [loaded, setLoaded] = useState<(Size & { src: string }) | null>(null);
  useEffect(() => {
    if (!src) return;
    const image = new Image();
    image.onload = () => setLoaded({ src, w: image.naturalWidth, h: image.naturalHeight });
    image.src = src;
    return () => { image.onload = null; };
  }, [src]);
  const size = loaded && loaded.src === src ? loaded : null;

  const used = usedSettings(spec, params);
  const ran = data?.payload?.ran_params as Params | undefined;
  const stale = Boolean(ran)
    && used.some((s) => JSON.stringify(ran![s.key] ?? defaultParams(type)[s.key]) !== JSON.stringify(params[s.key]));
  const summary = used.map((s) => `${s.label}: ${shown(s, params[s.key])}`).join(' · ');

  const onSave = () => {
    const saved = Object.fromEntries(
      Object.entries(form).map(([key, value]) => [key, stored(spec.settings.find((s) => s.key === key), value)]),
    );
    rf.setNodes((nds) =>
      nds.map((n) =>
        n.id === id ? { ...n, data: { ...n.data, payload: { ...(n.data?.payload || {}), params: saved } } } : n,
      ),
    );
    setOpen(false);
  };

  let borderColor = 'border-lime-500';
  if (selected) borderColor = 'border-lime-400 ring-2 ring-lime-500';
  else if (isRunning) borderColor = 'border-yellow-500 ring-2 ring-yellow-500/50';

  const targetHandleClass = (connected: boolean) => `w-2 h-2 rounded-full border-2 transition-all duration-300 ${
    isFault && !connected
      ? '!bg-red-500 !border-red-300 !w-4 !h-4 shadow-[0_0_10px_rgba(239,68,68,1)] ring-4 ring-red-500/30'
      : 'bg-white border-gray-500'
  }`;
  const sourceHandleClass = 'w-2 h-2 rounded-full border-2 transition-all duration-300 bg-white border-gray-500';

  return (
    <div className={`bg-gray-800 border-2 rounded-xl shadow-2xl w-72 text-gray-200 overflow-visible transition-all duration-200 ${borderColor}`}>
      {!spec.inputs && <Handle type="target" position={Position.Left} className={targetHandleClass(isConnected)} style={{ top: '50%', transform: 'translateY(-50%)' }} />}
      <Handle type="source" position={Position.Right} className={sourceHandleClass} style={{ top: '50%', transform: 'translateY(-50%)' }} />

      <div className="bg-gray-700 text-lime-400 rounded-t-xl px-2 py-2 flex items-center justify-between font-bold">
        <div>{spec.title}</div>
        <div className="flex items-center gap-2">
          <button
            onClick={() => { if (!isRunning) data?.onRunNode?.(id); }}
            disabled={isRunning}
            className={`px-2 py-1 rounded text-xs font-semibold transition-colors duration-200 text-white ${
              isRunning ? 'bg-yellow-600 cursor-wait opacity-80' : 'bg-lime-700 hover:bg-lime-800'
            }`}
          >
            {isRunning ? 'Running...' : '▶ Run'}
          </button>

          {spec.settings.length > 0 && <span className="relative inline-flex items-center group">
            <button
              aria-label={`Open ${spec.title} settings`}
              onClick={() => { setForm(params); setOpen(true); }}
              className="h-5 w-5 rounded-full bg-white flex items-center justify-center shadow ring-2 ring-gray-500/60 hover:ring-gray-500/80 transition focus:outline-none"
            >
              <SettingsSlidersIcon className="h-3.5 w-3.5" />
            </button>
            <span role="tooltip" className="pointer-events-none absolute bottom-full left-1/2 -translate-x-1/2 mb-2 whitespace-nowrap rounded bg-gray-900 px-2 py-1 text-xs text-white opacity-0 shadow-lg ring-1 ring-black/20 transition-opacity duration-150 group-hover:opacity-100 z-50 font-normal">
              Settings
              <span className="absolute top-full left-1/2 -translate-x-1/2 border-4 border-transparent border-t-gray-900" />
            </span>
          </span>}
        </div>
      </div>

      <div className="p-4 space-y-2">
        {spec.inputs?.map((input, i) => (
          // The row spans the node, so that its handle sits on the node's edge beside its name.
          <div key={input.field} className="relative -mx-4 px-4 text-[11px] font-semibold text-gray-400">
            <Handle type="target" position={Position.Left} id={`input${i + 1}`} className={targetHandleClass(wired(`input${i + 1}`))} style={{ top: '50%', transform: 'translateY(-50%)' }} />
            Input {i + 1}: {input.label}
          </div>
        ))}
        {resized && size && (
          <p role="status" className="text-xs text-yellow-400">
            Input 2 was resized from {resized[0]} x {resized[1]} to {size.w} x {size.h} to match Input 1.
          </p>
        )}
        {size && (
          <div className="flex items-center justify-between gap-2 text-[11px] text-gray-400 font-semibold tracking-tight">
            <span>Dimensions: {size.w} x {size.h}</span>
            {spec.axes && (
              <button type="button" onClick={() => setLarger(true)} className="nodrag rounded border border-gray-700 px-2 py-1 text-lime-400 hover:border-lime-500">⤢ Larger</button>
            )}
          </div>
        )}

        {src && size && (spec.axes
          ? <SpectrumPicture src={src} size={size} maxWidth={`calc(2rem + ${(224 * size.w) / size.h}px)`} />
          : <img src={src} alt={spec.title} draggable={false} className="w-full rounded-lg border border-gray-700 shadow-md object-contain max-h-56" />)}

        <p className="text-sm text-gray-300">{isSuccess || url ? summary : spec.inputs ? 'Connect two pictures and run' : 'Connect Image Input and run'}</p>
        {stale && <p role="status" className="text-xs text-yellow-400">Settings changed: run again to update the picture.</p>}
      </div>

      <div className="grid grid-cols-4 border-t-2 border-gray-700 px-1 pb-2 pt-1.5 text-xs font-medium">
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-red-400">start</span><div className={statusDot(data?.status === 'start', 'bg-red-500')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-cyan-400">running</span><div className={statusDot(data?.status === 'running', 'bg-cyan-400 animate-pulse')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-green-400">success</span><div className={statusDot(isSuccess, 'bg-green-500')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-yellow-400">fault</span><div className={statusDot(data?.status === 'fault', 'bg-yellow-500')} /></div>
      </div>

      {larger && src && size && <LargerView title={spec.title} src={src} size={size} onClose={() => setLarger(false)} />}

      <Modal open={open} title={`${spec.title} Settings`} onClose={() => setOpen(false)}>
        <div className="space-y-4 text-xs text-gray-300">
          {usedSettings(spec, form).map((setting) => (
            <Field key={setting.key} setting={setting} value={form[setting.key]} onChange={(value) => setForm((f) => ({ ...f, [setting.key]: value }))} />
          ))}
          <div className="flex justify-end gap-2 pt-5 border-t border-gray-700 mt-4">
            <button onClick={() => setOpen(false)} className="px-4 py-1.5 rounded bg-gray-700 text-xs cursor-pointer hover:bg-gray-600 transition text-white">Cancel</button>
            <button onClick={onSave} className="px-4 py-1.5 rounded bg-lime-700 text-white text-xs font-bold cursor-pointer hover:bg-lime-800 transition">Save</button>
          </div>
        </div>
      </Modal>
    </div>
  );
});

export default FrequencyNode;
