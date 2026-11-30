import type { Edge, Node } from 'reactflow';

import type { CustomNodeData } from '../types';
import { apiFetch } from './http';


export type TemplateVisibility = 'private' | 'public';

export type WorkflowDocument = {
  version: 1;
  nodes: Node<CustomNodeData>[];
  edges: Edge[];
};

export type TemplateOwner = {
  id: number;
  display_name: string;
  avatar_url: string | null;
};

// Template ชนิดนี้เป็นเฉลยของบท ไม่ใช่ Template ปกติ (T3b-2) null = อยู่ของบทเดิมที่หาไม่พบแล้ว
export type TemplateLessonSummary = {
  lesson_id: number | null;
  lesson_title: string | null;
  course_id: number | null;
  course_title: string | null;
  deleted: boolean;
};

export type TemplateSummary = {
  id: number;
  owner_id: number;
  owner: TemplateOwner;
  name: string;
  description: string;
  visibility: TemplateVisibility;
  cover_url: string | null;
  comments_enabled: boolean;
  is_official: boolean;
  official_key: string | null;
  kind: 'regular' | 'lesson_answer';
  lesson: TemplateLessonSummary | null;
  created_at: string;
  updated_at: string;
};

export type TemplateDetail = TemplateSummary & {
  workflow: WorkflowDocument;
};

export type TemplateComment = {
  id: number;
  template_id: number;
  author_id: number;
  author: TemplateOwner;
  body: string;
  created_at: string;
};

export type CurrentWorkflow = {
  name: string;
  workflow: WorkflowDocument;
};

type TemplateCreatePayload = {
  name: string;
  description: string;
  visibility: TemplateVisibility;
  workflow: WorkflowDocument;
  // true เฉพาะ admin/ผู้สอน (server ตรวจซ้ำ) บังคับ visibility = public และ workflow ต้องมีโหนด
  is_official?: boolean;
};

type TemplateUpdatePayload = Partial<TemplateCreatePayload>;

async function readJson<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof body.detail === 'string' ? body.detail : 'Template request failed';
    throw new Error(detail);
  }
  return body as T;
}

export async function listPublicTemplates(): Promise<TemplateSummary[]> {
  return readJson<TemplateSummary[]>(await apiFetch('/api/templates'));
}

export async function listOfficialTemplates(): Promise<TemplateSummary[]> {
  return readJson<TemplateSummary[]>(await apiFetch('/api/templates/official'));
}

export async function listMyTemplates(): Promise<TemplateSummary[]> {
  return readJson<TemplateSummary[]>(await apiFetch('/api/templates/mine'));
}

export async function getPlatformTemplate(templateId: number): Promise<TemplateDetail> {
  return readJson<TemplateDetail>(await apiFetch(`/api/templates/${templateId}`));
}

export async function createPlatformTemplate(
  payload: TemplateCreatePayload,
): Promise<TemplateDetail> {
  return readJson<TemplateDetail>(await apiFetch('/api/templates', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }));
}

export async function updatePlatformTemplate(
  templateId: number,
  payload: TemplateUpdatePayload,
): Promise<TemplateDetail> {
  return readJson<TemplateDetail>(await apiFetch(`/api/templates/${templateId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }));
}

// Soft delete ฝั่ง server (templates.deleted_at) สิทธิ์: Official = admin/ผู้สอน, template ทั่วไป = เจ้าของ
export async function deletePlatformTemplate(templateId: number): Promise<void> {
  await readJson<unknown>(await apiFetch(`/api/templates/${templateId}`, {
    method: 'DELETE',
  }));
}

/** ชนิดและขนาดภาพปกที่ server รับ (server/routers/templates.py) */
export const COVER_TYPES = 'image/png,image/jpeg,image/webp';
export const MAX_COVER_BYTES = 5 * 1024 * 1024;

export async function uploadTemplateCover(
  templateId: number,
  file: File,
): Promise<TemplateDetail> {
  const formData = new FormData();
  formData.append('file', file);
  return readJson<TemplateDetail>(await apiFetch(`/api/templates/${templateId}/cover`, {
    method: 'POST',
    body: formData,
  }));
}

export async function loadPlatformTemplate(templateId: number): Promise<TemplateDetail> {
  return readJson<TemplateDetail>(await apiFetch(`/api/templates/${templateId}/load`, {
    method: 'POST',
  }));
}

export async function listTemplateComments(templateId: number): Promise<TemplateComment[]> {
  return readJson<TemplateComment[]>(await apiFetch(`/api/templates/${templateId}/comments`));
}

export async function createTemplateComment(
  templateId: number,
  body: string,
): Promise<TemplateComment> {
  return readJson<TemplateComment>(await apiFetch(`/api/templates/${templateId}/comments`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ body }),
  }));
}

export async function deleteTemplateComment(
  templateId: number,
  commentId: number,
): Promise<void> {
  await readJson<unknown>(await apiFetch(`/api/templates/${templateId}/comments/${commentId}`, {
    method: 'DELETE',
  }));
}

export async function updateTemplateCommentsSetting(
  templateId: number,
  commentsEnabled: boolean,
): Promise<TemplateSummary> {
  return readJson<TemplateSummary>(await apiFetch(`/api/admin/templates/${templateId}/comments`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ comments_enabled: commentsEnabled }),
  }));
}

export function sanitizeWorkflowDocument(
  nodes: Node<CustomNodeData>[],
  edges: Edge[],
): WorkflowDocument {
  const cleanNodes = nodes.map((node) => {
    const nodeFields = { ...node };
    delete nodeFields.selected;
    delete nodeFields.dragging;

    const dataFields = { ...node.data };
    const payload = dataFields.payload;
    delete dataFields.onRunNode;
    delete dataFields.onCancelNode;
    delete dataFields.payload;
    const cleanData: CustomNodeData = {
      ...dataFields,
      label: node.data.label,
      status: 'idle',
    };

    // Runtime image/output data is machine-specific. Algorithm parameters are portable.
    if (payload?.params !== undefined) {
      cleanData.payload = { params: payload.params };
    }

    return { ...nodeFields, data: cleanData };
  });

  const cleanEdges = edges.map((edge) => {
    const cleanEdge = { ...edge };
    delete cleanEdge.selected;
    return cleanEdge;
  });
  return JSON.parse(JSON.stringify({ version: 1, nodes: cleanNodes, edges: cleanEdges })) as WorkflowDocument;
}
