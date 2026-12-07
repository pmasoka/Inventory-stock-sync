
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
}

function formatDate(value: string | null) {
  if (!value) return "Not available yet";
  return new Date(value).toLocaleString();
}

function formatNumber(value: number | null | undefined) {
  return value == null ? "Not available yet" : value.toLocaleString();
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
        if (!cancelled) setLoading(false);
      }
    }

    loadDashboard();

    return () => {
      cancelled = true;
      if (interval) clearInterval(interval);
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

  const fileIsValid = stockStatus?.csv_status === "ok";

  const statusIsHealthy =
    stockStatus?.status === "dry_run_ready" ||
    stockStatus?.status === "queue_updated";

  const isDryRun = stockStatus?.mode === "dry_run";

  return (
    <main className="dashboard-page">
      <header className="dashboard-header">
        <div>
          <h1>Wildberries Stock Sync</h1>
          <p>Stock synchronization dashboard</p>
        </div>

        <button onClick={handleLogout} className="logout-button">
          Logout
        </button>
      </header>

      <section className="dashboard-content">
        <h2>Welcome, {user.username}!</h2>
        <p>You are successfully logged in.</p>

        {/* Stock file monitoring */}
        <div className="dashboard-card">
          <h3>Stock File Monitoring</h3>

          {stockError && (
            <p className="monitoring-error">{stockError}</p>
          )}

          {!stockStatus && !stockError && (
            <p>Waiting for the first stock file check...</p>
          )}

          {stockStatus && (
            <>
              <p>
                <strong>CSV file status:</strong>{" "}
                <span
                  className={
                    fileIsValid ? "status-success" : "status-warning"
                  }
                >
                  {(stockStatus.csv_status || "unknown").toUpperCase()}
                </span>
              </p>

              <p>
                <strong>Total CSV rows:</strong>{" "}
                {formatNumber(stockStatus.total_rows)}
              </p>

              <p>
                <strong>Unique products:</strong>{" "}
                {formatNumber(stockStatus.unique_products)}
              </p>

              <p>
                <strong>Last file check:</strong>{" "}
                {formatDate(stockStatus.checked_at)}
              </p>

              {stockStatus.errors.length > 0 && (
                <div>
                  <strong>Errors:</strong>
                  <ul>
                    {stockStatus.errors.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </div>

        {/* Synchronization planning */}
        <div className="dashboard-card">
          <h3>Wildberries Synchronization</h3>

          {stockStatus ? (
            <>
              <p>
                <strong>Monitoring status:</strong>{" "}
                <span
                  className={
                    statusIsHealthy ? "status-success" : "status-warning"
                  }
                >
                  {stockStatus.status.toUpperCase()}
                </span>
              </p>

              <p>
                <strong>Mode:</strong>{" "}
                {stockStatus.mode.toUpperCase()}
              </p>

              <p>
                <strong>Warehouse ID:</strong>{" "}
                {stockStatus.warehouse_id ?? "Not available"}
              </p>

              <p>
                <strong>Planned stock updates:</strong>{" "}
                {formatNumber(stockStatus.planned_updates)}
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
                <strong>Conflicting barcodes:</strong>{" "}
                {formatNumber(stockStatus.conflicting_barcodes)}
              </p>

              <p>
                <strong>Last dry-run completion:</strong>{" "}
                {formatDate(stockStatus.last_dry_run_completed_at)}
              </p>

              <p>
                <strong>Last real synchronization:</strong>{" "}
                {formatDate(stockStatus.last_sync_completed_at)}
              </p>
            </>
          ) : (
            <p>Stock synchronization information is not available.</p>
          )}
        </div>

        {/* Queue monitoring */}
        <div className="dashboard-card">
          <h3>Stock Synchronization Queue</h3>

          {stockStatus ? (
            <>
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

              <hr />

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
                <strong>Successfully updated:</strong>{" "}
                {formatNumber(stockStatus.successful_updates)}
              </p>

              <p>
                <strong>Failed products:</strong>{" "}
                {formatNumber(stockStatus.failed_products)}
              </p>

              <p>
                <strong>Wildberries requests sent:</strong>{" "}
                {formatNumber(stockStatus.requests_sent)}
              </p>

              <p className="monitoring-note">
                {isDryRun
                  ? "DRY RUN mode is active. The synchronization plan is being checked, but products are not being added to the queue or sent to Wildberries."
                  : "Queue monitoring is active. Product counts are read from the synchronization database."}
              </p>
            </>
          ) : (
            <p>Queue information is not available.</p>
          )}
        </div>

        {/* Account information */}
        <div className="dashboard-card">
          <h3>Account Information</h3>

          <p><strong>Username:</strong> {user.username}</p>
          <p><strong>Email:</strong> {user.email}</p>
          <p><strong>User ID:</strong> {user.id}</p>

          <p>
            <strong>Account status:</strong>{" "}
            {user.is_active ? "Active" : "Inactive"}
          </p>
        </div>
      </section>
    </main>
  );
}
