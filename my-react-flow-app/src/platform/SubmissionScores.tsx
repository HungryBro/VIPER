// ผลตรวจรายเกณฑ์ คะแนนรวม และค่าดิบ (T10) ใช้ทั้งแผงของผู้เรียนและหน้างานของผู้สอน
// ประโยคของแต่ละเกณฑ์มาจากผู้เรียก: ผู้เรียนกับผู้สอนเห็นข้อความต่างกัน
import { RAW_LABELS } from './criteria';
import { percentText, rawText } from './submissionText';
import type { CriterionMetric } from './types';
import './styles/SubmissionScores.css';

export type ScoreRow = {
  id: string;
  label: string;
  metric?: CriterionMetric;
  pct: number;
  raw: number | string | null;
  reason: string | null;
  warning: string | null;
};

const level = (pct: number) => (pct >= 85 ? 'high' : pct >= 50 ? 'mid' : 'low');

export default function SubmissionScores({
  focusWorst = false,
  structurePct,
  totalPct,
  score,
  maxScore,
  overridden,
  rows,
}: {
  /** redesign R10: ผลที่ตรวจสำเร็จบอกเกณฑ์ที่ได้น้อยที่สุดเป็นข้อแรก (ลำดับเกณฑ์ในรายการคงเดิม) */
  focusWorst?: boolean;
  structurePct: number | null;
  totalPct: number | null;
  score: number | null;
  maxScore: number;
  overridden: boolean;
  rows: ScoreRow[];
}) {
  const measured = rows.filter((row) => row.raw !== null);
  const worst = focusWorst && rows.length > 1 ? rows.reduce((low, row) => (row.pct < low.pct ? row : low)) : null;
  return (
    <div className="submission-scores">
      {worst && worst.pct < 100 && (
        <div className="submission-scores-focus">
          ควรแก้ก่อน: <strong>{worst.label}</strong> ได้ {percentText(worst.pct)}
        </div>
      )}
      {structurePct !== null && <div>โครงสร้าง {percentText(structurePct)}</div>}
      {rows.length > 0 && (
        <ul>
          {rows.map((row) => (
            <li key={row.id} data-level={level(row.pct)}>
              <div className="submission-scores-line">
                <span>{row.label}</span>
                <span>{percentText(row.pct)}</span>
              </div>
              <div className="submission-scores-bar" aria-hidden="true">
                <div style={{ width: `${Math.min(100, Math.max(0, row.pct))}%` }} />
              </div>
              {row.reason && <div>{row.reason}</div>}
              {row.warning && <div>คำเตือน: {row.warning}</div>}
            </li>
          ))}
        </ul>
      )}
      {score !== null && (
        <div className="submission-scores-total">
          <strong>
            {totalPct !== null && `รวม ${percentText(totalPct)} → `}คะแนน {score}/{maxScore}
          </strong>
          {overridden && <span className="submission-scores-badge">ผู้สอนแก้คะแนน</span>}
        </div>
      )}
      {measured.length > 0 && (
        <details>
          <summary>ดูรายละเอียด</summary>
          <dl>
            {measured.map((row) => (
              <div key={row.id}>
                <dt>{row.label}{row.metric && ` (${RAW_LABELS[row.metric]})`}</dt>
                <dd>{rawText(row.raw)}</dd>
              </div>
            ))}
          </dl>
        </details>
      )}
    </div>
  );
}
