
"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiRequest } from "@/lib/api";
import { getToken, clearToken } from "@/lib/auth";

interface User {
  id: number;
  username: string;
  email: string;
  is_active: boolean;
  created_at: string;
}

interface LatestSyncRun {
  id: number;
  warehouse_id: number;
  status: string;
  total_products: number;
  successful_products: number;
  failed_products: number;
  started_at: string | null;
  completed_at: string | null;
}

interface FailedProduct {
  id: number;
  warehouse_id: number;
  chrt_id: number;
  nm_id: number | null;
  vendor_code: string | null;
  barcode: string;
  barcodes: string[];
  quantity: number;
  attempts: number;
  last_http_status: number | null;
  last_error: string | null;
  last_attempt_at: string | null;
  updated_at: string | null;
}

interface StockStatus {
  status: string;
  mode: string;
  checked_at: string | null;
  last_run_completed_at: string | null;
  last_dry_run_completed_at: string | null;
  last_sync_completed_at: string | null;

  warehouse_id: number | null;
  csv_status: string | null;
  total_rows: number;
  unique_products: number;
  planned_updates: number;
  unmatched_barcodes: number;
  ambiguous_barcodes: number;
  conflicting_barcodes: number;

  queue_created: number;
  queue_updated: number;
  queue_unchanged: number;

  pending_products: number;
  processing_products: number;
  retry_wait_products: number;

  successful_updates: number | null;
  failed_products: number | null;
  requests_sent: number;
  errors: string[];

  latest_sync_run: LatestSyncRun | null;
  sync_run_id: number | null;
  sync_run_status: string | null;
  sync_run_started_at: string | null;
  sync_run_completed_at: string | null;
  sync_run_total_products: number;
  sync_run_successful_products: number;
  sync_run_failed_products: number;
  failed_product_details: FailedProduct[];

  live_synchronization_enabled: boolean;
  zero_stock_protection_enabled: boolean;
  stocks_poll_interval_seconds: number;
}

function formatDate(value: string | null | undefined) {
  if (!value) return "Not available yet";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Invalid date";
  }

  return date.toLocaleString();
}

function formatNumber(value: number | null | undefined) {
  return value == null ? "Not available yet" : value.toLocaleString();
}

function formatStatus(value: string | null | undefined) {
  return value
    ? value.replaceAll("_", " ").toUpperCase()
    : "NOT AVAILABLE";
}

function RequirementTitle({
  number,
  children,
}: {
  number: string;
  children: React.ReactNode;
}) {
  return (
    <h3>
      Requirement {number} — {children}
    </h3>
  );
}

export default function DashboardPage() {
  const router = useRouter();

  const [user, setUser] = useState<User | null>(null);
  const [stockStatus, setStockStatus] = useState<StockStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [stockError, setStockError] = useState("");

  useEffect(() => {
    let interval: ReturnType<typeof setInterval> | undefined;
    let cancelled = false;

    async function loadStockStatus(token: string) {
      try {
        const result = await apiRequest<StockStatus>(
          "/api/v1/stock/status",
          {
            method: "GET",
            token,
          }
        );

        if (!cancelled) {
          setStockStatus(result);
          setStockError("");
        }
      } catch (err) {
        if (!cancelled) {
          setStockError(
            err instanceof Error
              ? err.message
              : "Unable to load stock monitoring information."
          );
        }
      }
    }

    async function loadDashboard() {
      const token = getToken();

      if (!token) {
        router.replace("/login");
        setLoading(false);
        return;
      }

      try {
        const currentUser = await apiRequest<User>(
          "/api/v1/auth/me",
          {
            method: "GET",
            token,
          }
        );

        if (cancelled) return;

        setUser(currentUser);

        await loadStockStatus(token);

        if (!cancelled) {
          interval = setInterval(() => {
            loadStockStatus(token);
          }, 15000);
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error
              ? err.message
              : "Unable to load your account."
          );

          clearToken();
          router.replace("/login");
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    }

    loadDashboard();

    return () => {
      cancelled = true;

      if (interval) {
        clearInterval(interval);
      }
    };
  }, [router]);

  function handleLogout() {
    clearToken();
    router.replace("/login");
  }

  if (loading) {
    return <main className="dashboard-page">Loading dashboard...</main>;
  }

  if (!user) {
    return (
      <main className="dashboard-page">
        <p>{error || "Redirecting to login..."}</p>
      </main>
    );
  }

  const latestRun = stockStatus?.latest_sync_run ?? null;

  const csvStatus = stockStatus?.csv_status ?? "unknown";
  const fileIsValid = csvStatus === "ok";
  const fileIsMissing = csvStatus === "missing";
  const fileIsEmpty = csvStatus === "empty";
  const fileIsInvalid = csvStatus === "invalid";

  const liveEnabled =
    stockStatus?.live_synchronization_enabled ?? false;

  // This setting controls whether missing/empty CSV files are
  // permitted to enqueue zero-stock updates.
  const zeroStockAllowed =
    stockStatus?.zero_stock_protection_enabled ?? false;

  const pollingInterval =
    stockStatus?.stocks_poll_interval_seconds ?? 60;

  const isDryRun = stockStatus?.mode === "dry_run";

  return (
    <main className="dashboard-page">
      <header className="dashboard-header">
        <div>
          <h1>Wildberries Stock Sync</h1>
          <p>Assignment requirements monitoring dashboard</p>
        </div>

        <button onClick={handleLogout} className="logout-button">
          Logout
        </button>
      </header>

      <section className="dashboard-content">
        <h2>Welcome, {user.username}!</h2>
        <p>You are successfully logged in.</p>

        {stockError && (
          <div className="dashboard-card">
            <p className="monitoring-error">{stockError}</p>
          </div>
        )}

        {!stockStatus && !stockError && (
          <div className="dashboard-card">
            <p>Waiting for the first stock monitoring result...</p>
          </div>
        )}

        {stockStatus && (
          <>
            {/* REQUIREMENT 1 */}
            <div className="dashboard-card">
              <RequirementTitle number="1">
                Read exchange/stocks.csv Every Minute
              </RequirementTitle>

              <p>
                <strong>Stock file:</strong> exchange/stocks.csv
              </p>

              <p>
                <strong>File monitoring interval:</strong>{" "}
                {pollingInterval} seconds
              </p>

              <p>
                <strong>CSV file status:</strong>{" "}
                <span
                  className={
                    fileIsValid ? "status-success" : "status-warning"
                  }
                >
                  {formatStatus(csvStatus)}
                </span>
              </p>

              <p>
                <strong>Total CSV rows:</strong>{" "}
                {formatNumber(stockStatus.total_rows)}
              </p>

              <p>
                <strong>Unique barcodes:</strong>{" "}
                {formatNumber(stockStatus.unique_products)}
              </p>

              <p>
                <strong>Last file check:</strong>{" "}
                {formatDate(stockStatus.checked_at)}
              </p>

              <p className="monitoring-note">
                The backend checks the stock file every{" "}
                {pollingInterval} seconds. The dashboard refreshes its
                monitoring information every 15 seconds.
              </p>
            </div>

            {/* REQUIREMENT 2 */}
            <div className="dashboard-card">
              <RequirementTitle number="2">
                Send Stock Levels to Wildberries Using the Official Seller API
              </RequirementTitle>

              <p>
                <strong>Configured warehouse ID:</strong>{" "}
                {stockStatus.warehouse_id ?? "Not available"}
              </p>

              <p>
                <strong>Live synchronization:</strong>{" "}
                <span
                  className={
                    liveEnabled ? "status-success" : "status-warning"
                  }
                >
                  {liveEnabled ? "ENABLED" : "DISABLED"}
                </span>
              </p>

              <p>
                <strong>Synchronization mode:</strong>{" "}
                {formatStatus(stockStatus.mode)}
              </p>

              <p>
                <strong>Planned stock updates:</strong>{" "}
                {formatNumber(stockStatus.planned_updates)}
              </p>

              <p>
                <strong>Last real synchronization completion:</strong>{" "}
                {formatDate(stockStatus.last_sync_completed_at)}
              </p>

              <p className="monitoring-note">
                The stock update integration is configured, but live
                synchronization is currently disabled. No stock update
                requests are being sent to Wildberries.
              </p>
            </div>

            {/* REQUIREMENT 3 */}
            <div className="dashboard-card">
              <RequirementTitle number="3">
                Update Each Product Individually
              </RequirementTitle>

              <p>
                <strong>Planned individual product updates:</strong>{" "}
                {formatNumber(stockStatus.planned_updates)}
              </p>

              <p>
                <strong>Wildberries requests sent:</strong>{" "}
                {formatNumber(stockStatus.requests_sent)}
              </p>

              <p>
                <strong>Unmatched barcodes:</strong>{" "}
                {formatNumber(stockStatus.unmatched_barcodes)}
              </p>

              <p>
                <strong>Ambiguous barcodes:</strong>{" "}
                {formatNumber(stockStatus.ambiguous_barcodes)}
              </p>

              <p>
                <strong>Conflicting product mappings:</strong>{" "}
                {formatNumber(stockStatus.conflicting_barcodes)}
              </p>

              <p className="monitoring-note">
                The synchronization queue processes products individually.
                The planned update count is not a count of completed API
                requests. Live request execution has not yet been verified.
              </p>
            </div>

            {/* REQUIREMENT 4 */}
            <div className="dashboard-card">
              <RequirementTitle number="4">
                Keep Wildberries Stock Levels Up to Date at All Times
              </RequirementTitle>

              <p>
                <strong>Monitoring status:</strong>{" "}
                <span
                  className={
                    stockStatus.status === "dry_run_ready" ||
                    stockStatus.status === "queue_updated"
                      ? "status-success"
                      : "status-warning"
                  }
                >
                  {formatStatus(stockStatus.status)}
                </span>
              </p>

              <p>
                <strong>Stock file check interval:</strong>{" "}
                {pollingInterval} seconds
              </p>

              <p>
                <strong>Last monitoring cycle:</strong>{" "}
                {formatDate(stockStatus.last_run_completed_at)}
              </p>

              <p>
                <strong>Last dry-run completion:</strong>{" "}
                {formatDate(stockStatus.last_dry_run_completed_at)}
              </p>

              <p>
                <strong>Last real synchronization completion:</strong>{" "}
                {formatDate(stockStatus.last_sync_completed_at)}
              </p>

              <p className="monitoring-note">
                Automatic file monitoring is active. Continuous live
                synchronization and the required completion time have not
                yet been verified. Live synchronization is currently
                disabled.
              </p>
            </div>

            {/* REQUIREMENT 5 */}
            <div className="dashboard-card">
              <RequirementTitle number="5">
                If CSV Is Missing or Empty, Set All Product Stock Levels to Zero
              </RequirementTitle>

              <p>
                <strong>Missing CSV handling:</strong>{" "}
                <span
                  className={
                    fileIsMissing ? "status-warning" : "status-success"
                  }
                >
                  {fileIsMissing
                    ? "MISSING FILE DETECTED"
                    : "READY WHEN REQUIRED"}
                </span>
              </p>

              <p>
                <strong>Empty CSV handling:</strong>{" "}
                <span
                  className={
                    fileIsEmpty ? "status-warning" : "status-success"
                  }
                >
                  {fileIsEmpty
                    ? "EMPTY FILE DETECTED"
                    : "READY WHEN REQUIRED"}
                </span>
              </p>

              <p>
                <strong>Zero-stock planning:</strong>{" "}
                <span className="status-success">
                  SUPPORTED
                </span>
              </p>

              <p>
                <strong>Invalid CSV handling:</strong>{" "}
                <span
                  className={
                    fileIsInvalid ? "status-warning" : "status-success"
                  }
                >
                  {fileIsInvalid
                    ? "SYNCHRONIZATION BLOCKED"
                    : "INVALID FILES ARE BLOCKED"}
                </span>
              </p>

              <p>
                <strong>Allow live zero-stock updates when CSV is missing
                or empty:</strong>{" "}
                <span
                  className={
                    zeroStockAllowed ? "status-warning" : "status-success"
                  }
                >
                  {zeroStockAllowed ? "ENABLED" : "DISABLED"}
                </span>
              </p>

              <p>
                <strong>Live synchronization:</strong>{" "}
                {liveEnabled ? "ENABLED" : "DISABLED"}
              </p>

              <p className="monitoring-note">
                Missing or empty files can produce a zero-stock plan for
                mapped products. However, the current configuration blocks
                adding that plan to the live synchronization queue. Invalid
                CSV files are blocked and must not trigger stock updates.
              </p>

              <p className="monitoring-note">
                Current safety configuration: live synchronization is
                disabled and permission for live zero-stock updates is
                disabled. No live stock changes are being made.
              </p>
            </div>

            {/* REQUIREMENT 6 */}
            <div className="dashboard-card">
              <RequirementTitle number="6">
                Retry Failed Requests Until Success
              </RequirementTitle>

              <p>
                <strong>Pending products:</strong>{" "}
                {formatNumber(stockStatus.pending_products)}
              </p>

              <p>
                <strong>Currently processing:</strong>{" "}
                {formatNumber(stockStatus.processing_products)}
              </p>

              <p>
                <strong>Waiting for retry:</strong>{" "}
                {formatNumber(stockStatus.retry_wait_products)}
              </p>

              <p>
                <strong>Successful queue items:</strong>{" "}
                {formatNumber(stockStatus.successful_updates)}
              </p>

              <p>
                <strong>Failed queue items:</strong>{" "}
                {formatNumber(stockStatus.failed_products)}
              </p>

              <p className="monitoring-note">
                Queue retry and failure statistics are displayed here.
                Failed-request retry behavior still needs final verification
                against the exact requirement.
              </p>
            </div>

            {/* REQUIREMENT 7 */}
            <div className="dashboard-card">
              <RequirementTitle number="7">
                Log Every Request and Response in Full
              </RequirementTitle>

              <p>
                <strong>Wildberries requests sent:</strong>{" "}
                {formatNumber(stockStatus.requests_sent)}
              </p>

              <p>
                <strong>Synchronization errors:</strong>{" "}
                {stockStatus.errors.length}
              </p>

              {stockStatus.errors.length > 0 && (
                <div>
                  <strong>Reported errors:</strong>
                  <ul>
                    {stockStatus.errors.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              <p className="monitoring-note">
                Queue records include fields for the last request and
                response. Full request/response logging and its visibility
                still need final verification.
              </p>
            </div>

            {/* REQUIREMENT 8 */}
            <div className="dashboard-card">
              <RequirementTitle number="8">
                Display Synchronization Monitoring Information
              </RequirementTitle>

              <h4>Latest Synchronization Run</h4>

              {latestRun ? (
                <>
                  <p>
                    <strong>Run ID:</strong> {latestRun.id}
                  </p>

                  <p>
                    <strong>Run status:</strong>{" "}
                    <span
                      className={
                        latestRun.status === "completed"
                          ? "status-success"
                          : "status-warning"
                      }
                    >
                      {formatStatus(latestRun.status)}
                    </span>
                  </p>

                  <p>
                    <strong>Warehouse ID:</strong>{" "}
                    {latestRun.warehouse_id}
                  </p>

                  <p>
                    <strong>Started at:</strong>{" "}
                    {formatDate(latestRun.started_at)}
                  </p>

                  <p>
                    <strong>Completed at:</strong>{" "}
                    {formatDate(latestRun.completed_at)}
                  </p>

                  <hr />

                  <p>
                    <strong>Total products in this run:</strong>{" "}
                    {formatNumber(latestRun.total_products)}
                  </p>

                  <p>
                    <strong>Successfully synchronized products:</strong>{" "}
                    {formatNumber(latestRun.successful_products)}
                  </p>

                  <p>
                    <strong>Failed products:</strong>{" "}
                    {formatNumber(latestRun.failed_products)}
                  </p>

                  <p className="monitoring-note">
                    These statistics belong to the latest synchronization
                    run, not the lifetime queue totals.
                  </p>
                </>
              ) : (
                <p>
                  No synchronization runs have been recorded yet.
                  A dry run does not create a synchronization run.
                </p>
              )}

              <hr />

              <h4>Synchronization Queue</h4>

              <p>
                <strong>New products queued:</strong>{" "}
                {formatNumber(stockStatus.queue_created)}
              </p>

              <p>
                <strong>Existing products updated in queue:</strong>{" "}
                {formatNumber(stockStatus.queue_updated)}
              </p>

              <p>
                <strong>Unchanged products:</strong>{" "}
                {formatNumber(stockStatus.queue_unchanged)}
              </p>

             <h4>Individual Failed Products</h4>

{stockStatus.failed_product_details?.length > 0 ? (
  <div className="failed-products-list">
    <p>
      Showing the latest{" "}
      {stockStatus.failed_product_details.length} failed
      product records (maximum 100).
    </p>

    {stockStatus.failed_product_details.map((product) => (
      <div className="dashboard-card" key={product.id}>
        <p>
          <strong>Queue item ID:</strong> {product.id}
        </p>

        <p>
          <strong>Barcode:</strong> {product.barcode}
        </p>

        <p>
          <strong>Related barcodes:</strong>{" "}
          {product.barcodes?.length
            ? product.barcodes.join(", ")
            : product.barcode}
        </p>

        <p>
          <strong>Wildberries chrtID:</strong>{" "}
          {product.chrt_id}
        </p>

        <p>
          <strong>Wildberries nmID:</strong>{" "}
          {product.nm_id ?? "Not available"}
        </p>

        <p>
          <strong>Vendor code:</strong>{" "}
          {product.vendor_code ?? "Not available"}
        </p>

        <p>
          <strong>Warehouse ID:</strong>{" "}
          {product.warehouse_id}
        </p>

        <p>
          <strong>Requested quantity:</strong>{" "}
          {product.quantity}
        </p>

        <p>
          <strong>Total attempts:</strong>{" "}
          {product.attempts}
        </p>

        <p>
          <strong>Last HTTP status:</strong>{" "}
          {product.last_http_status ?? "Not available"}
        </p>

        <p>
          <strong>Last attempt:</strong>{" "}
          {formatDate(product.last_attempt_at)}
        </p>

        <p>
          <strong>Last updated:</strong>{" "}
          {formatDate(product.updated_at)}
        </p>

        <p>
          <strong>Failure reason:</strong>
        </p>

        <pre className="error-details">
          {product.last_error || "No error message recorded."}
        </pre>
      </div>
    ))}
  </div>
) : (
  <p className="monitoring-note">
    No permanently failed products are currently recorded.
  </p>
)}

<p className="monitoring-note">
  This list shows products whose queue status is failed.
  Products waiting for another retry are shown separately
  in Requirement 6.
</p>
            </div>

            {/* Account information */}
            <div className="dashboard-card">
              <h3>Account Information</h3>

              <p>
                <strong>Username:</strong> {user.username}
              </p>

              <p>
                <strong>Email:</strong> {user.email}
              </p>

              <p>
                <strong>User ID:</strong> {user.id}
              </p>

              <p>
                <strong>Account status:</strong>{" "}
                {user.is_active ? "Active" : "Inactive"}
              </p>
            </div>
          </>
        )}
      </section>
    </main>
  );
}
