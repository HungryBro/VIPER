// น้ำหนักคะแนนสองชั้น (Q138–Q142): slider โครงสร้าง ↔ ผลลัพธ์ และแถบแบ่งส่วนผลลัพธ์
import { useState } from 'react';
import type { KeyboardEvent, PointerEvent } from 'react';

import { criterionNodeName, KIND_LABELS, type AnswerNode, type CriterionForm } from './criteria';
import { applyWeights, isResult, moveDivider, setPercent, split, structurePoints } from './weights';

// ต้องตรงกับ .weight-segment (flex-basis) และ .weight-divider (width) ใน LessonLabDesigner.css
const SEGMENT_BASIS = 24;
const DIVIDER_WIDTH = 16;
const COLORS = 6;

export default function WeightSplit({
  criteria,
  ratios,
  nodes,
  onChange,
}: {
  criteria: CriterionForm[];
  nodes: AnswerNode[];
  ratios: number[];
  onChange: (next: CriterionForm[], ratios: number[]) => void;
}) {
  // base = สัดส่วนก่อนเริ่มพิมพ์ กันตัวเลขระหว่างพิมพ์ (4 ก่อน 45) ทำให้ช่องอื่นเพี้ยน
  const [typing, setTyping] = useState<{ id: string; text: string; base: number[] } | null>(null);
  const results = criteria.filter(isResult);
  const hasStructure = results.length < criteria.length;
  if (!hasStructure && results.length < 2) return null;

  const structure = structurePoints(criteria);
  const percents = split(100, ratios);
  const labels = results.map((item) => criterionNodeName(item, nodes) ?? KIND_LABELS[item.kind]);
  const names = labels.map((label, index) =>
    (labels.indexOf(label) !== labels.lastIndexOf(label) ? `${label} (${labels.slice(0, index + 1).filter((other) => other === label).length})` : label));
  const setPercents = (next: number[]) => onChange(applyWeights(criteria, structure, next), next);

  const drag = (event: PointerEvent<HTMLDivElement>, index: number) => {
    if (!event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const bar = event.currentTarget.parentElement!.getBoundingClientRect();
    const free = bar.width - results.length * SEGMENT_BASIS - (results.length - 1) * DIVIDER_WIDTH;
    if (free <= 0) return;
    const fixed = (index + 1) * SEGMENT_BASIS + (index + 0.5) * DIVIDER_WIDTH;
    const before = percents.slice(0, index).reduce((total, percent) => total + percent, 0);
    setPercents(moveDivider(percents, index, ((event.clientX - bar.left - fixed) / free) * 100 - before));
  };
  const press = (event: KeyboardEvent, index: number) => {
    const step = event.shiftKey ? 10 : 1;
    const to: Record<string, number> = {
      ArrowLeft: percents[index] - step,
      ArrowDown: percents[index] - step,
      ArrowRight: percents[index] + step,
      ArrowUp: percents[index] + step,
      Home: 0,
      End: 100,
    };
    if (!(event.key in to)) return;
    event.preventDefault();
    setPercents(moveDivider(percents, index, to[event.key]));
  };

  return (
    <div className="weight-split" role="group" aria-label="น้ำหนักคะแนน">
      <h3>น้ำหนักคะแนน</h3>
      {hasStructure && (
        <div className="weight-top">
          <span>โครงสร้าง {structure}%</span>
          <input
            type="range"
            min={0}
            max={100}
            disabled={!results.length}
            aria-label="แบ่งคะแนนระหว่างโครงสร้างกับผลลัพธ์"
            aria-valuetext={`โครงสร้าง ${structure}% ผลลัพธ์ ${100 - structure}%`}
            value={structure}
            onChange={(event) => onChange(applyWeights(criteria, Number(event.target.value), ratios), ratios)}
          />
          <span>ผลลัพธ์ {100 - structure}%</span>
        </div>
      )}
      {results.length > 1 && (
        <div className={structure === 100 ? 'weight-results empty' : 'weight-results'}>
          {structure === 100 && <p className="weight-hint small">เลื่อน slider ด้านบนเพื่อให้ส่วนผลลัพธ์มีคะแนน</p>}
          <p className="muted small">ผลลัพธ์ (รวม 100% ของส่วนผลลัพธ์) ลากเส้นคั่นเพื่อแบ่ง</p>
          <div className="weight-bar">
            {results.map((item, index) => [
              index > 0 && (
                <div
                  key={`${item.id}-divider`}
                  className="weight-divider"
                  role="slider"
                  tabIndex={0}
                  aria-label={`เส้นคั่นระหว่าง ${names[index - 1]} กับ ${names[index]}`}
                  aria-valuemin={0}
                  aria-valuemax={percents[index - 1] + percents[index]}
                  aria-valuenow={percents[index - 1]}
                  aria-valuetext={`${names[index - 1]} ${percents[index - 1]}% ${names[index]} ${percents[index]}%`}
                  onPointerDown={(event) => {
                    event.preventDefault();
                    event.currentTarget.focus();
                    event.currentTarget.setPointerCapture(event.pointerId);
                  }}
                  onPointerMove={(event) => drag(event, index - 1)}
                  onKeyDown={(event) => press(event, index - 1)}
                />
              ),
              <div
                key={item.id}
                className="weight-segment"
                data-color={index % COLORS}
                style={{ flexGrow: percents[index] }}
                title={`${names[index]} ${percents[index]}%`}
              >
                <span>{names[index]} {percents[index]}%</span>
              </div>,
            ])}
          </div>
          <ul className="weight-legend">
            {results.map((item, index) => (
              <li key={item.id}>
                <span className="weight-swatch" data-color={index % COLORS} aria-hidden="true" />
                <span className="weight-name">{names[index]}</span>
                <input
                  type="number"
                  min={0}
                  max={100}
                  aria-label={`สัดส่วนของ ${names[index]} (%)`}
                  value={typing?.id === item.id ? typing.text : percents[index]}
                  onChange={(event) => {
                    const text = event.target.value;
                    const base = typing?.id === item.id ? typing.base : percents;
                    setTyping({ id: item.id, text, base });
                    if (text !== '') setPercents(setPercent(base, index, Number(text)));
                  }}
                  onBlur={() => setTyping(null)}
                />
                <span>% · {item.weight} คะแนน</span>
                {percents[index] === 0 && <span className="weight-off">ไม่นับ</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
