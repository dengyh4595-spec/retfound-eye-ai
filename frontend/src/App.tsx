import { Navigate, Route, Routes } from "react-router-dom";
import { AccessGate } from "./components/AccessGate";
import { Layout } from "./components/Layout";
import { UploadPage } from "./pages/UploadPage";
import { ReportPage } from "./pages/ReportPage";
import { HistoryPage } from "./pages/HistoryPage";

export function App() {
  return (
    <AccessGate>
      <Routes>
        <Route element={<Layout />}>
          <Route path="/" element={<UploadPage />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/reports/:taskId" element={<ReportPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </AccessGate>
  );
}
