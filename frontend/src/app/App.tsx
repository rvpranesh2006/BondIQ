import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { LayoutShell } from "../components/LayoutShell";
import { DemandAnalysisPage } from "../pages/DemandAnalysisPage";
import { MarketDataPage } from "../pages/MarketDataPage";
import { OverviewPage } from "../pages/OverviewPage";
import { PricingWorkbenchPage } from "../pages/PricingWorkbenchPage";
import { StressTestingPage } from "../pages/StressTestingPage";
import { SystemInfoPage } from "../pages/SystemInfoPage";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LayoutShell />}>
          <Route index element={<PricingWorkbenchPage />} />
          <Route path="overview" element={<OverviewPage />} />
          <Route path="stress-testing" element={<StressTestingPage />} />
          <Route path="market-data" element={<MarketDataPage />} />
          <Route path="demand" element={<DemandAnalysisPage />} />
          <Route path="system" element={<SystemInfoPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
