export type Principal = {
  username: string
  user_id: string
  enterprise_id: string
  role: 'admin' | 'member'
  department_ids: string[]
}

export type Department = { id: string; enterprise_id: string; name: string; slug: string }
export type Member = {
  user_id: string
  email: string
  enterprise_id: string
  role: string
  department_ids: string[]
}
export type Document = {
  id: string
  title: string
  original_filename: string
  department_id: string
  status: string
  page_count: number
  created_at: string
}
export type ChatResult = {
  answer: string
  sources: Array<{ document_title?: string; page_number?: number; modality?: string }>
  retrieval_status: string
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const response = await fetch(`/api/v1${path}`, { ...init, headers, credentials: 'include' })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = body?.detail
    throw new Error(typeof detail === 'string' ? detail : `Request failed (${response.status})`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export async function pdfUrl(documentId: string): Promise<string> {
  const response = await fetch(`/api/v1/documents/${encodeURIComponent(documentId)}/download`, {
    credentials: 'include',
  })
  if (!response.ok) throw new Error('Could not open this PDF')
  return URL.createObjectURL(await response.blob())
}
