import axios from 'axios';

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').trim()
  .replace(/\/+$/, '').replace(/\/api$/, '');

const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'X-Session-Mode': 'cookie',
    'Content-Type': 'application/json',
  },
  timeout: 60000, // 60s timeout for agent execution
  withCredentials: true,
});

let session = new AbortController();
const pending = new Map();

export function clearRequests() {
  session.abort();
  session = new AbortController();
  pending.clear();
}

apiClient.interceptors.request.use(config => {
  if (/\/auth\/(login|register|logout)$/.test(config.url)) clearRequests();
  config.signal = session.signal;
  return config;
}, undefined, { synchronous: true });

// Share concurrent reads (including React StrictMode mounts) only until the
// response arrives. A write invalidates reads started before that mutation.
function get(url) {
  if (!pending.has(url)) {
    const request = apiClient.get(url).then(r => r.data).finally(() => {
      if (pending.get(url) === request) pending.delete(url);
    });
    pending.set(url, request);
  }
  return pending.get(url);
}

// Response interceptor to handle 401 errors on protected requests
apiClient.interceptors.response.use(
  (response) => {
    if (response.config.signal.aborted) throw new axios.CanceledError();
    if (response.config.method !== 'get') pending.clear();
    return response;
  },
  (error) => {
    const requestUrl = error.config?.url || '';
    const isAuthAttempt =
      requestUrl.includes('/auth/login') || requestUrl.includes('/auth/register');

    if (error.response?.status === 401 && !isAuthAttempt && error.config.signal === session.signal) {
      // Token expired or invalid on a protected call
      window.dispatchEvent(new Event('auth:unauthorized'));
    }
    return Promise.reject(error);
  }
);

export const api = {
  // Health check
  getHealth: () => get('/api/ready'),
  getServiceInfo: () => get('/api/health'),

  // Auth endpoints
  register: async (name, email, password) => {
    const response = await apiClient.post('/api/auth/register', { name, email, password });
    return response.data;
  },

  login: async (email, password) => {
    const response = await apiClient.post('/api/auth/login', { email, password });
    return response.data;
  },

  logout: async () => {
    const response = await apiClient.post('/api/auth/logout');
    return response.data;
  },

  getCurrentUser: () => get('/api/auth/me'),

  // List all available datasets
  getDatasets: () => get('/api/datasets'),

  // Get schema & preview details for a dataset
  getDatasetDetails: (datasetId) => get(`/api/datasets/${encodeURIComponent(datasetId)}`),

  // Upload CSV or Excel dataset
  uploadDataset: async (file) => {
    const formData = new FormData();
    formData.append('file', file);
    const response = await apiClient.post('/api/upload', formData, {
      headers: {
        "Content-Type": "multipart/form-data",
      },
    });
    return response.data;
  },

  // Remove an uploaded dataset file
  deleteDataset: async (datasetId) => {
    const response = await apiClient.delete(`/api/datasets/${encodeURIComponent(datasetId)}`);
    return response.data;
  },

  // Submit natural language question
  askQuestion: async (datasetId, question) => {
    const response = await apiClient.post('/api/query', {
      dataset_id: datasetId,
      question: question,
    });
    return response.data;
  },

  // Get interaction logs history
  getHistory: (limit = 50) => get(`/api/history?limit=${limit}`),

  // ─── V2 Endpoints ────────────────────────────────────────

  // Get comprehensive profiling report
  getProfile: (datasetId) => get(`/api/profile/${encodeURIComponent(datasetId)}`),

  // Get quality score + validation issues
  getQualityScore: async (datasetId) => {
    const response = await apiClient.get(`/api/quality/${encodeURIComponent(datasetId)}`);
    return response.data;
  },

  // Get auto-generated insights
  getInsights: async (datasetId) => {
    const response = await apiClient.get(`/api/insights/${encodeURIComponent(datasetId)}`);
    return response.data;
  },

  // Clean dataset with specified operations
  cleanDataset: async (datasetId, operations = []) => {
    const response = await apiClient.post('/api/clean', {
      dataset_id: datasetId,
      operations: operations,
    });
    return response.data;
  },

  // Get rich dataset summary (LLM context)
  getDatasetSummary: async (datasetId) => {
    const response = await apiClient.get(`/api/summary/${encodeURIComponent(datasetId)}`);
    return response.data;
  },

  // Export analysis result as PDF
  exportPdf: async (analysisResult, datasetName) => {
    const response = await apiClient.post('/api/export/pdf', {
      analysis_result: analysisResult,
      dataset_name: datasetName,
    }, {
      responseType: 'blob',
      // Custom validateStatus to not throw on error status codes
      // so we can read the error blob and parse it
      validateStatus: (status) => status < 500 && status !== 401,
    });
    
    // Check if response is an error (non-2xx)
    if (response.status < 200 || response.status >= 300) {
      // Parse error blob as JSON
      let errorDetail = 'Failed to export PDF';
      if (response.data instanceof Blob) {
        try {
          const text = await response.data.text();
          const errorData = JSON.parse(text);
          errorDetail = errorData.detail || errorData.error || errorDetail;
        } catch {
          errorDetail = `Server error: ${response.status}`;
        }
      }
      const error = new Error(errorDetail);
      error.response = { data: { detail: errorDetail }, status: response.status };
      throw error;
    }
    
    return response.data;
  },
};

export default api;
