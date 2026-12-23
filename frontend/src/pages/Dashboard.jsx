import React, { useState, useEffect, useCallback, useRef } from 'react';
import Navbar from '../components/Navbar/Navbar';
import Sidebar from '../components/Sidebar/Sidebar';
import ChatWorkspace from '../components/Chat/ChatWorkspace';
import UploadCard from '../components/Upload/UploadCard';
import CleaningModal from '../components/Cleaning/CleaningModal';
import api from '../services/api';
import toast from 'react-hot-toast';
import { Upload } from 'lucide-react';
import { Modal } from '../components/ui';

export default function Dashboard() {
  const [datasets, setDatasets] = useState([]);
  const [activeDataset, setActiveDataset] = useState(null);
  const [datasetDetails, setDatasetDetails] = useState(null);
  const [historyLogs, setHistoryLogs] = useState([]);
  const [messages, setMessages] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [isLoadingHistory, setIsLoadingHistory] = useState(false);
  const [isConnected, setIsConnected] = useState(true);
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);
  const [showCleaningModal, setShowCleaningModal] = useState(false);
  const [bannerDismissed, setBannerDismissed] = useState(false);

  const [dataVersion, setDataVersion] = useState(0);
  const requests = useRef({ list: 0, history: 0 });

  // Fetch dataset details when activeDataset changes
  useEffect(() => {
    setDatasetDetails(null);
    setBannerDismissed(false);
    if (!activeDataset) return;
    let current = true;
    api.getDatasetDetails(activeDataset).then(details => {
      if (current) setDatasetDetails(details);
    }).catch(err => {
      if (current && err.code !== 'ERR_CANCELED' && err.response?.status !== 401) {
        toast.error(err.response?.data?.detail || 'Failed to load dataset details.');
      }
    });
    return () => { current = false; };
  }, [activeDataset, dataVersion]);

  // Keyboard Escape key to close modal
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' && showUploadModal) {
        setShowUploadModal(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [showUploadModal]);

  const fetchDatasets = useCallback(async () => {
    const id = ++requests.current.list;
    try {
      const data = await api.getDatasets();
      if (id !== requests.current.list) return;
      const next = data.datasets || [];
      setDatasets(next);
      setActiveDataset(prev => next.some(d => d.dataset_id === prev) ? prev : next[0]?.dataset_id ?? null);
    } catch (err) {
      if (id === requests.current.list && err.code !== 'ERR_CANCELED' && err.response?.status !== 401) {
        toast.error(err.response?.data?.detail || 'Failed to load datasets.');
      }
    }
  }, []);

  const fetchHistory = useCallback(async () => {
    const id = ++requests.current.history;
    setIsLoadingHistory(true);
    try {
      const data = await api.getHistory(50);
      if (id === requests.current.history) setHistoryLogs(data.logs || []);
    } catch (err) {
      if (id === requests.current.history && err.code !== 'ERR_CANCELED' && err.response?.status !== 401) {
        toast.error('Failed to fetch history');
      }
    } finally {
      if (id === requests.current.history) setIsLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    const current = requests.current;
    fetchDatasets();
    fetchHistory();
    api.getHealth().then(() => setIsConnected(true), () => setIsConnected(false));
    return () => {
      current.list++;
      current.history++;
    };
  }, [fetchDatasets, fetchHistory]);

  const handleUploadFiles = async (files) => {
    const results = [];

    for (const file of files) {
      const res = await api.uploadDataset(file);
      results.push(res);
    }

    await fetchDatasets();
    if (results.length > 0) {
      setActiveDataset(results[results.length - 1].dataset_id);
      setDataVersion(v => v + 1);
    }
    setShowUploadModal(false);
    return results;
  };

  const handleDeleteDataset = async (datasetId) => {
    if (!datasetId) return;

    const confirmed = window.confirm(`Remove ${datasetId} from the workspace?`);
    if (!confirmed) return;

    try {
      await api.deleteDataset(datasetId);
      toast.success(`${datasetId} removed.`);

      setMessages(previous => previous.filter(message => message.datasetId !== datasetId));
      await fetchDatasets();
    } catch (err) {
      if (err.code === 'ERR_CANCELED' || err.response?.status === 401) return;
      const errorMsg = err?.response?.data?.error || err?.response?.data?.detail || 'Failed to remove dataset.';
      toast.error(errorMsg);
    }
  };

  const handleCleaningComplete = async (result) => {
    await fetchDatasets();
    if (result?.cleaned_dataset_id) {
      setActiveDataset(result.cleaned_dataset_id);
      setDataVersion(v => v + 1);
    }
    setShowCleaningModal(false);
  };

  const handleSendMessage = async (questionText) => {
    if (!activeDataset) {
      toast.error('Please select or upload a dataset first!');
      setShowUploadModal(true);
      return;
    }

    // Append User Question to trajectory
    const userMsg = {
      role: 'user',
      content: questionText,
      datasetId: activeDataset,
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setIsLoading(true);

    try {
      const response = await api.askQuestion(activeDataset, questionText);

      // Append Assistant Response
      const assistantMsg = {
        role: 'assistant',
        question: questionText,
        dataset_id: activeDataset,
        timestamp: response.timestamp,
        answer: response.answer,
        explanation: response.explanation,
        table: response.table,
        chart_url: response.chart_url,
        chart_data: response.chart_data,
        generated_code: response.generated_code,
        analysis_plan: response.analysis_plan,
        latency_ms: response.latency_ms,
        datasetId: activeDataset,
        status: 'SUCCESS',
      };

      setMessages((prev) => [...prev, assistantMsg]);
      toast.success('Analysis complete!');
      fetchHistory(); // Refresh sidebar history
    } catch (err) {
      if (err.code === 'ERR_CANCELED' || err.response?.status === 401) return;
      const errorMsg = err?.response?.data?.error || err?.response?.data?.detail || 'Analysis query failed.';
      toast.error(errorMsg);

      const errorAssistantMsg = {
        role: 'assistant',
        answer: `⚠️ Execution Error: ${errorMsg}`,
        explanation: errorMsg,
        table: null,
        chart_url: null,
        chart_data: null,
        generated_code: '# Execution failed',
        latency_ms: 0,
        datasetId: activeDataset,
        status: 'ERROR',
      };

      setMessages((prev) => [...prev, errorAssistantMsg]);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSelectHistoryItem = (item) => {
    const requestedDataset = item.dataset_name;
    const datasetExists = datasets.some((d) => d.dataset_id === requestedDataset);
    if (requestedDataset && requestedDataset !== activeDataset && datasetExists) {
      setActiveDataset(requestedDataset);
    } else if (requestedDataset && requestedDataset !== activeDataset && !datasetExists) {
      toast.error(`Dataset ${requestedDataset} is no longer available. Keeping the current dataset.`);
    }

    const replayedUserMsg = {
      role: 'user',
      content: item.question,
      datasetId: requestedDataset,
    };

    const replayedAssistantMsg = {
      role: 'assistant',
      question: item.question,
      timestamp: item.timestamp,
      answer: item.answer || item.result_summary || item.error_message,
      explanation: item.answer || item.result_summary,
      table: item.table ?? null,
      chart_url: item.chart_url,
      chart_data: item.chart_data ?? null,
      analysis_plan: item.analysis_plan,
      generated_code: item.generated_code,
      latency_ms: item.latency_ms,
      dataset_id: item.dataset_name,
      datasetId: item.dataset_name,
      status: item.status?.toUpperCase(),
    };

    setMessages([replayedUserMsg, replayedAssistantMsg]);
  };

  const handleNewAnalysis = () => {
    setMessages([]);
  };

  return (
    <div className="min-h-screen bg-background text-text-primary flex flex-col font-sans selection:bg-primary/30 selection:text-primary relative">
      {/* Global 3D scene is rendered by App */}
      <Navbar
        activeDataset={activeDataset}
        isConnected={isConnected}
        onToggleMobileSidebar={() => setIsMobileSidebarOpen(!isMobileSidebarOpen)}
      />

      <div className="flex flex-1 overflow-hidden relative z-10">
        <Sidebar
          datasets={datasets}
          activeDataset={activeDataset}
          onSelectDataset={setActiveDataset}
          datasetDetails={datasetDetails}
          historyLogs={historyLogs}
          onSelectHistory={handleSelectHistoryItem}
          onNewAnalysis={handleNewAnalysis}
          onOpenUploadModal={() => setShowUploadModal(true)}
          onDeleteDataset={handleDeleteDataset}
          isLoadingHistory={isLoadingHistory}
          onRefreshHistory={fetchHistory}
          isMobileOpen={isMobileSidebarOpen}
          onCloseMobile={() => setIsMobileSidebarOpen(false)}
        />

        <ChatWorkspace
          messages={messages}
          onSendMessage={handleSendMessage}
          activeDataset={activeDataset}
          datasetDetails={datasetDetails}
          isLoading={isLoading}
          onOpenUploadModal={() => setShowUploadModal(true)}
          onOpenCleaning={() => setShowCleaningModal(true)}
          onDismissBanner={() => setBannerDismissed(true)}
          bannerDismissed={bannerDismissed}
        />
      </div>

      {/* Upload Dataset Modal Dialog */}
      <Modal
        isOpen={showUploadModal}
        onClose={() => setShowUploadModal(false)}
        title="Upload Dataset"
        size="lg"
      >
        <div className="flex items-center space-x-2 text-text-primary font-bold text-lg mb-4">
          <div className="w-8 h-8 rounded-lg bg-primary/10 border border-primary/20 flex items-center justify-center text-primary">
            <Upload className="w-4 h-4" aria-hidden="true" />
          </div>
        </div>
        <UploadCard
          onUploadFiles={handleUploadFiles}
          isUploading={isUploading}
          setIsUploading={setIsUploading}
        />
      </Modal>

      <CleaningModal
        isOpen={showCleaningModal}
        onClose={() => setShowCleaningModal(false)}
        datasetId={activeDataset}
        validationIssues={datasetDetails?.validation?.issues}
        onCleaningComplete={handleCleaningComplete}
      />
    </div>
  );
}
