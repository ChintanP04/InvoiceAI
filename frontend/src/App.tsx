import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { DashboardPage } from './pages/DashboardPage';
import { NewInvoicePage } from './pages/NewInvoicePage';
import { ProcurementPage } from './pages/ProcurementPage';
import { RunDetailPage } from './pages/RunDetailPage';
import { RunHistoryPage } from './pages/RunHistoryPage';

export function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/new" element={<NewInvoicePage />} />
          <Route path="/runs/:runId" element={<RunDetailPage />} />
          <Route path="/history" element={<RunHistoryPage />} />
          <Route path="/procurement" element={<ProcurementPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}

export default App;
