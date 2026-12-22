/**
 * 按后端契约组织的端点函数。页面只从这里取数据，不直接拼 URL。
 * 新增数据源时，这里只增不改：源级别的差异都在 Source.categories / requires 里表达。
 */
import { http } from './client'
import type {
  BatchAccepted,
  BatchRequest,
  ClearHistoryResponse,
  ConfigResponse,
  ConfigUpdateResponse,
  DeleteResponse,
  EntityResponse,
  HealthResponse,
  HistoryListQuery,
  HistoryListResponse,
  IcpQueryParams,
  IcpType,
  IcpUpstreamResponse,
  Job,
  JobListQuery,
  JobListResponse,
  JobRetryResponse,
  LoginRequest,
  LoginResponse,
  LogoutResponse,
  LogsResponse,
  MeResponse,
  QueryAccepted,
  QueryRequest,
  SourceListResponse,
} from './types'

export * from './types'
export { institutionsApi } from './institutions'
export { quickApi } from './quick'
export { schemaApi } from './schema'
export {
  API_BASE,
  ApiError,
  USE_MOCK,
  getToken,
  setToken,
  setUnauthorizedHandler,
  http,
  request,
} from './client'

export const authApi = {
  login: (body: LoginRequest) =>
    http.post<LoginResponse>('/api/auth/login', body, { timeoutMs: 20_000 }),
  logout: () => http.post<LogoutResponse>('/api/auth/logout'),
  me: () => http.get<MeResponse>('/api/auth/me', { timeoutMs: 10_000 }),
}

export const sourcesApi = {
  list: () => http.get<SourceListResponse>('/api/sources', { timeoutMs: 15_000 }),
}

export const queryApi = {
  create: (body: QueryRequest) =>
    http.post<QueryAccepted>('/api/query', body, { timeoutMs: 60_000 }),
  listJobs: (query: JobListQuery = {}) =>
    http.get<JobListResponse>('/api/jobs', {
      query: { limit: query.limit, offset: query.offset, state: query.state },
    }),
  getJob: (id: string) => http.get<Job>(`/api/jobs/${encodeURIComponent(id)}`),
  /** 只重试失败的源，后端返回新作业 id（成功的源不再打一次） */
  retryJob: (id: string) =>
    http.post<JobRetryResponse>(`/api/jobs/${encodeURIComponent(id)}/retry`, undefined, {
      timeoutMs: 30_000,
    }),
}

export const batchApi = {
  create: (body: BatchRequest) => http.post<BatchAccepted>('/api/batch', body, { timeoutMs: 60_000 }),
}

export const icpApi = {
  /** GET 透传：返回上游原始结构 */
  list: (type: IcpType, params: IcpQueryParams) =>
    http.get<IcpUpstreamResponse>(`/api/icp/${type}`, {
      query: {
        search: params.search,
        pageNum: params.pageNum,
        pageSize: params.pageSize,
        proxy: params.proxy,
      },
      timeoutMs: 60_000,
    }),
  /** POST 透传：关键词较长时用，避免 URL 编码问题 */
  post: (type: IcpType, body: IcpQueryParams) =>
    http.post<IcpUpstreamResponse>(`/api/icp/${type}`, body, { timeoutMs: 60_000 }),
}

export const historyApi = {
  list: (query: HistoryListQuery = {}) =>
    http.get<HistoryListResponse>('/api/history', {
      query: { limit: query.limit, offset: query.offset, type: query.type },
    }),
  remove: (id: string | number) => http.del<DeleteResponse>(`/api/history/${encodeURIComponent(String(id))}`),
  clear: () => http.del<ClearHistoryResponse>('/api/history'),
}

export const configApi = {
  get: () => http.get<ConfigResponse>('/api/config', { timeoutMs: 20_000 }),
  update: (config: ConfigResponse['config']) =>
    http.put<ConfigUpdateResponse>('/api/config', { config }, { timeoutMs: 30_000 }),
}

export const logsApi = {
  recent: (limit = 200) => http.get<LogsResponse>('/api/logs/recent', { query: { limit } }),
}

export const entitiesApi = {
  get: (key: string) => http.get<EntityResponse>(`/api/entities/${encodeURIComponent(key)}`),
}

export const healthApi = {
  get: () => http.get<HealthResponse>('/api/health', { timeoutMs: 8000 }),
}
