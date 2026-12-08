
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

/* Bilingual text helper: Russian first, English underneath. */
function Bilingual({
  ru,
  en,
}: {
  ru: string;
  en: string;
}) {
  return (
    <span className="bilingual-text">
      <span>{ru}</span>
      <small>{en}</small>
    </span>
  );
}

function formatDate(value: string | null | undefined) {
  if (!value) return "Пока нет данных / Not available yet";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Некорректная дата / Invalid date";
  }

  return date.toLocaleString();
}

function formatNumber(value: number | null | undefined) {
  return value == null
    ? "Пока нет данных / Not available yet"
    : value.toLocaleString();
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
      Требование {number} / Requirement {number} — {children}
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
              : "Не удалось загрузить данные мониторинга запасов. / Unable to load stock monitoring information."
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
              : "Не удалось загрузить ваш аккаунт. / Unable to load your account."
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
    return (
      <main className="dashboard-page">
        <Bilingual
          ru="Загрузка панели управления..."
          en="Loading dashboard..."
        />
      </main>
    );
  }

  if (!user) {
    return (
      <main className="dashboard-page">
        <p>
          {error || "Перенаправление на страницу входа... / Redirecting to login..."}
        </p>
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
          <p>
            <Bilingual
              ru="Панель мониторинга требований задания"
              en="Assignment requirements monitoring dashboard"
            />
          </p>
        </div>

        <button onClick={handleLogout} className="logout-button">
          <Bilingual ru="Выйти" en="Logout" />
        </button>
      </header>

      <section className="dashboard-content">
        <h2>
          Добро пожаловать, {user.username}!
          <br />
          <small>Welcome, {user.username}!</small>
        </h2>

        <p>
          <Bilingual
            ru="Вы успешно вошли в систему."
            en="You are successfully logged in."
          />
        </p>

        {stockError && (
          <div className="dashboard-card">
            <p className="monitoring-error">{stockError}</p>
          </div>
        )}

        {!stockStatus && !stockError && (
          <div className="dashboard-card">
            <p>
              <Bilingual
                ru="Ожидание первого результата мониторинга запасов..."
                en="Waiting for the first stock monitoring result..."
              />
            </p>
          </div>
        )}

        {stockStatus && (
          <>
            {/* REQUIREMENT 1 */}
            <div className="dashboard-card">
              <RequirementTitle number="1">
                <Bilingual
                  ru="Чтение файла exchange/stocks.csv каждую минуту"
                  en="Read exchange/stocks.csv Every Minute"
                />
              </RequirementTitle>

              <p>
                <strong>
                  <Bilingual ru="Файл запасов:" en="Stock file:" />
                </strong>{" "}
                exchange/stocks.csv
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Интервал проверки файла:"
                    en="File monitoring interval:"
                  />
                </strong>{" "}
                {pollingInterval} секунд / seconds
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Статус CSV-файла:"
                    en="CSV file status:"
                  />
                </strong>{" "}
                <span
                  className={
                    fileIsValid ? "status-success" : "status-warning"
                  }
                >
                  {formatStatus(csvStatus)}
                </span>
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Всего строк в CSV:"
                    en="Total CSV rows:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.total_rows)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Уникальные штрихкоды:"
                    en="Unique barcodes:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.unique_products)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Последняя проверка файла:"
                    en="Last file check:"
                  />
                </strong>{" "}
                {formatDate(stockStatus.checked_at)}
              </p>

              <p className="monitoring-note">
                Сервер проверяет файл с данными о запасах каждые{" "}
                {pollingInterval} секунд.
                <br />
                The backend checks the stock file every{" "}
                {pollingInterval} seconds.
                <br />
                Панель обновляет информацию мониторинга каждые 15 секунд.
                <br />
                The dashboard refreshes its monitoring information every 15 seconds.
              </p>
            </div>

            {/* REQUIREMENT 2 */}
            <div className="dashboard-card">
              <RequirementTitle number="2">
                <Bilingual
                  ru="Передача остатков в Wildberries через официальный API продавца"
                  en="Send Stock Levels to Wildberries Using the Official Seller API"
                />
              </RequirementTitle>

              <p>
                <strong>
                  <Bilingual
                    ru="ID настроенного склада:"
                    en="Configured warehouse ID:"
                  />
                </strong>{" "}
                {stockStatus.warehouse_id ?? "Недоступно / Not available"}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Синхронизация в реальном времени:"
                    en="Live synchronization:"
                  />
                </strong>{" "}
                <span
                  className={
                    liveEnabled ? "status-success" : "status-warning"
                  }
                >
                  {liveEnabled
                    ? "ВКЛЮЧЕНА / ENABLED"
                    : "ОТКЛЮЧЕНА / DISABLED"}
                </span>
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Режим синхронизации:"
                    en="Synchronization mode:"
                  />
                </strong>{" "}
                {formatStatus(stockStatus.mode)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Запланированные обновления остатков:"
                    en="Planned stock updates:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.planned_updates)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Последнее завершение реальной синхронизации:"
                    en="Last real synchronization completion:"
                  />
                </strong>{" "}
                {formatDate(stockStatus.last_sync_completed_at)}
              </p>

              <p className="monitoring-note">
                Интеграция для обновления остатков настроена, однако синхронизация в реальном времени сейчас отключена.
                <br />
                The stock update integration is configured, but live synchronization is currently disabled.
                <br />
                Запросы на обновление остатков в Wildberries не отправляются.
                <br />
                No stock update requests are being sent to Wildberries.
              </p>
            </div>

            {/* REQUIREMENT 3 */}
            <div className="dashboard-card">
              <RequirementTitle number="3">
                <Bilingual
                  ru="Индивидуальное обновление каждого товара"
                  en="Update Each Product Individually"
                />
              </RequirementTitle>

              <p>
                <strong>
                  <Bilingual
                    ru="Запланированные индивидуальные обновления:"
                    en="Planned individual product updates:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.planned_updates)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Отправлено запросов в Wildberries:"
                    en="Wildberries requests sent:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.requests_sent)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Несопоставленные штрихкоды:"
                    en="Unmatched barcodes:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.unmatched_barcodes)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Неоднозначные штрихкоды:"
                    en="Ambiguous barcodes:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.ambiguous_barcodes)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Конфликтующие сопоставления товаров:"
                    en="Conflicting product mappings:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.conflicting_barcodes)}
              </p>

              <p className="monitoring-note">
                Очередь синхронизации обрабатывает товары по отдельности.
                <br />
                The synchronization queue processes products individually.
                <br />
                Количество запланированных обновлений не означает количество выполненных API-запросов.
                <br />
                The planned update count is not a count of completed API requests.
                <br />
                Выполнение реальных запросов пока не проверено.
                <br />
                Live request execution has not yet been verified.
              </p>
            </div>

            {/* REQUIREMENT 4 */}
            <div className="dashboard-card">
              <RequirementTitle number="4">
                <Bilingual
                  ru="Поддержание актуальных остатков Wildberries"
                  en="Keep Wildberries Stock Levels Up to Date at All Times"
                />
              </RequirementTitle>

              <p>
                <strong>
                  <Bilingual
                    ru="Статус мониторинга:"
                    en="Monitoring status:"
                  />
                </strong>{" "}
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
                <strong>
                  <Bilingual
                    ru="Интервал проверки файла:"
                    en="Stock file check interval:"
                  />
                </strong>{" "}
                {pollingInterval} секунд / seconds
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Последний цикл мониторинга:"
                    en="Last monitoring cycle:"
                  />
                </strong>{" "}
                {formatDate(stockStatus.last_run_completed_at)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Последнее завершение тестового запуска:"
                    en="Last dry-run completion:"
                  />
                </strong>{" "}
                {formatDate(stockStatus.last_dry_run_completed_at)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Последнее завершение реальной синхронизации:"
                    en="Last real synchronization completion:"
                  />
                </strong>{" "}
                {formatDate(stockStatus.last_sync_completed_at)}
              </p>

              <p className="monitoring-note">
                Автоматический мониторинг файла активен.
                <br />
                Automatic file monitoring is active.
                <br />
                Непрерывная синхронизация в реальном времени и требуемое время её выполнения пока не проверены.
                <br />
                Continuous live synchronization and the required completion time have not yet been verified.
                <br />
                Синхронизация в реальном времени сейчас отключена.
                <br />
                Live synchronization is currently disabled.
              </p>
            </div>

            {/* REQUIREMENT 5 */}
            <div className="dashboard-card">
              <RequirementTitle number="5">
                <Bilingual
                  ru="Если CSV-файл отсутствует или пуст, установить остатки всех товаров в ноль"
                  en="If CSV Is Missing or Empty, Set All Product Stock Levels to Zero"
                />
              </RequirementTitle>

              <p>
                <strong>
                  <Bilingual
                    ru="Обработка отсутствующего CSV:"
                    en="Missing CSV handling:"
                  />
                </strong>{" "}
                <span
                  className={
                    fileIsMissing ? "status-warning" : "status-success"
                  }
                >
                  {fileIsMissing
                    ? "ФАЙЛ НЕ НАЙДЕН / MISSING FILE DETECTED"
                    : "ГОТОВО ПРИ НЕОБХОДИМОСТИ / READY WHEN REQUIRED"}
                </span>
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Обработка пустого CSV:"
                    en="Empty CSV handling:"
                  />
                </strong>{" "}
                <span
                  className={
                    fileIsEmpty ? "status-warning" : "status-success"
                  }
                >
                  {fileIsEmpty
                    ? "ФАЙЛ ПУСТ / EMPTY FILE DETECTED"
                    : "ГОТОВО ПРИ НЕОБХОДИМОСТИ / READY WHEN REQUIRED"}
                </span>
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Планирование нулевых остатков:"
                    en="Zero-stock planning:"
                  />
                </strong>{" "}
                <span className="status-success">
                  ПОДДЕРЖИВАЕТСЯ / SUPPORTED
                </span>
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Обработка некорректного CSV:"
                    en="Invalid CSV handling:"
                  />
                </strong>{" "}
                <span
                  className={
                    fileIsInvalid ? "status-warning" : "status-success"
                  }
                >
                  {fileIsInvalid
                    ? "СИНХРОНИЗАЦИЯ ЗАБЛОКИРОВАНА / SYNCHRONIZATION BLOCKED"
                    : "НЕКОРРЕКТНЫЕ ФАЙЛЫ БЛОКИРУЮТСЯ / INVALID FILES ARE BLOCKED"}
                </span>
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Разрешить обнуление остатков, если CSV отсутствует или пуст:"
                    en="Allow live zero-stock updates when CSV is missing or empty:"
                  />
                </strong>{" "}
                <span
                  className={
                    zeroStockAllowed ? "status-warning" : "status-success"
                  }
                >
                  {zeroStockAllowed
                    ? "ВКЛЮЧЕНО / ENABLED"
                    : "ОТКЛЮЧЕНО / DISABLED"}
                </span>
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Синхронизация в реальном времени:"
                    en="Live synchronization:"
                  />
                </strong>{" "}
                {liveEnabled
                  ? "ВКЛЮЧЕНА / ENABLED"
                  : "ОТКЛЮЧЕНА / DISABLED"}
              </p>

              <p className="monitoring-note">
                Отсутствующие или пустые файлы могут сформировать план обнуления остатков для сопоставленных товаров.
                <br />
                Missing or empty files can produce a zero-stock plan for mapped products.
                <br />
                Однако текущая конфигурация блокирует добавление этого плана в очередь реальной синхронизации.
                <br />
                However, the current configuration blocks adding that plan to the live synchronization queue.
                <br />
                Некорректные CSV-файлы блокируются и не должны запускать обновление остатков.
                <br />
                Invalid CSV files are blocked and must not trigger stock updates.
              </p>

              <p className="monitoring-note">
                Текущие настройки безопасности: синхронизация в реальном времени отключена, разрешение на обнуление остатков также отключено.
                <br />
                Current safety configuration: live synchronization is disabled and permission for live zero-stock updates is disabled.
                <br />
                Изменения остатков в реальном времени не выполняются.
                <br />
                No live stock changes are being made.
              </p>
            </div>

            {/* REQUIREMENT 6 */}
            <div className="dashboard-card">
              <RequirementTitle number="6">
                <Bilingual
                  ru="Повторять неудачные запросы до успешного выполнения"
                  en="Retry Failed Requests Until Success"
                />
              </RequirementTitle>

              <p>
                <strong>
                  <Bilingual
                    ru="Ожидающие товары:"
                    en="Pending products:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.pending_products)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Товары в обработке:"
                    en="Currently processing:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.processing_products)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Ожидают повторной попытки:"
                    en="Waiting for retry:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.retry_wait_products)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Успешные элементы очереди:"
                    en="Successful queue items:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.successful_updates)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Неудачные элементы очереди:"
                    en="Failed queue items:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.failed_products)}
              </p>

              <p className="monitoring-note">
                Здесь отображается статистика повторных попыток и ошибок очереди.
                <br />
                Queue retry and failure statistics are displayed here.
                <br />
                Поведение повторных попыток для неудачных запросов ещё необходимо окончательно проверить на соответствие требованиям.
                <br />
                Failed-request retry behavior still needs final verification against the exact requirement.
              </p>
            </div>

            {/* REQUIREMENT 7 */}
            <div className="dashboard-card">
              <RequirementTitle number="7">
                <Bilingual
                  ru="Полное журналирование каждого запроса и ответа"
                  en="Log Every Request and Response in Full"
                />
              </RequirementTitle>

              <p>
                <strong>
                  <Bilingual
                    ru="Отправлено запросов в Wildberries:"
                    en="Wildberries requests sent:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.requests_sent)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Ошибки синхронизации:"
                    en="Synchronization errors:"
                  />
                </strong>{" "}
                {stockStatus.errors.length}
              </p>

              {stockStatus.errors.length > 0 && (
                <div>
                  <strong>
                    <Bilingual
                      ru="Зафиксированные ошибки:"
                      en="Reported errors:"
                    />
                  </strong>
                  <ul>
                    {stockStatus.errors.map((item, index) => (
                      <li key={index}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              <p className="monitoring-note">
                Записи очереди содержат поля для последнего запроса и ответа.
                <br />
                Queue records include fields for the last request and response.
                <br />
                Полное журналирование запросов и ответов, а также возможность его просмотра, ещё необходимо окончательно проверить.
                <br />
                Full request/response logging and its visibility still need final verification.
              </p>
            </div>

            {/* REQUIREMENT 8 */}
            <div className="dashboard-card">
              <RequirementTitle number="8">
                <Bilingual
                  ru="Отображение информации мониторинга синхронизации"
                  en="Display Synchronization Monitoring Information"
                />
              </RequirementTitle>

              <h4>
                <Bilingual
                  ru="Последний запуск синхронизации"
                  en="Latest Synchronization Run"
                />
              </h4>

              {latestRun ? (
                <>
                  <p>
                    <strong>
                      <Bilingual ru="ID запуска:" en="Run ID:" />
                    </strong>{" "}
                    {latestRun.id}
                  </p>

                  <p>
                    <strong>
                      <Bilingual
                        ru="Статус запуска:"
                        en="Run status:"
                      />
                    </strong>{" "}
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
                    <strong>
                      <Bilingual
                        ru="ID склада:"
                        en="Warehouse ID:"
                      />
                    </strong>{" "}
                    {latestRun.warehouse_id}
                  </p>

                  <p>
                    <strong>
                      <Bilingual
                        ru="Время начала:"
                        en="Started at:"
                      />
                    </strong>{" "}
                    {formatDate(latestRun.started_at)}
                  </p>

                  <p>
                    <strong>
                      <Bilingual
                        ru="Время завершения:"
                        en="Completed at:"
                      />
                    </strong>{" "}
                    {formatDate(latestRun.completed_at)}
                  </p>

                  <hr />

                  <p>
                    <strong>
                      <Bilingual
                        ru="Всего товаров в этом запуске:"
                        en="Total products in this run:"
                      />
                    </strong>{" "}
                    {formatNumber(latestRun.total_products)}
                  </p>

                  <p>
                    <strong>
                      <Bilingual
                        ru="Успешно синхронизировано товаров:"
                        en="Successfully synchronized products:"
                      />
                    </strong>{" "}
                    {formatNumber(latestRun.successful_products)}
                  </p>

                  <p>
                    <strong>
                      <Bilingual
                        ru="Неудачно обработанные товары:"
                        en="Failed products:"
                      />
                    </strong>{" "}
                    {formatNumber(latestRun.failed_products)}
                  </p>

                  <p className="monitoring-note">
                    Эта статистика относится к последнему запуску синхронизации, а не к общему количеству элементов очереди за всё время.
                    <br />
                    These statistics belong to the latest synchronization run, not the lifetime queue totals.
                  </p>
                </>
              ) : (
                <p>
                  Запуски синхронизации пока не зарегистрированы.
                  <br />
                  No synchronization runs have been recorded yet.
                  <br />
                  Тестовый запуск не создаёт запись о запуске синхронизации.
                  <br />
                  A dry run does not create a synchronization run.
                </p>
              )}

              <hr />

              <h4>
                <Bilingual
                  ru="Очередь синхронизации"
                  en="Synchronization Queue"
                />
              </h4>

              <p>
                <strong>
                  <Bilingual
                    ru="Новые товары добавлены в очередь:"
                    en="New products queued:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.queue_created)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Существующие товары обновлены в очереди:"
                    en="Existing products updated in queue:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.queue_updated)}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Товары без изменений:"
                    en="Unchanged products:"
                  />
                </strong>{" "}
                {formatNumber(stockStatus.queue_unchanged)}
              </p>

              <h4>
                <Bilingual
                  ru="Отдельные товары с ошибками"
                  en="Individual Failed Products"
                />
              </h4>

              {stockStatus.failed_product_details?.length > 0 ? (
                <div className="failed-products-list">
                  <p>
                    Показаны последние{" "}
                    {stockStatus.failed_product_details.length} записей о товарах с ошибками (максимум 100).
                    <br />
                    Showing the latest{" "}
                    {stockStatus.failed_product_details.length} failed product records (maximum 100).
                  </p>

                  {stockStatus.failed_product_details.map((product) => (
                    <div className="dashboard-card" key={product.id}>
                      <p>
                        <strong>
                          <Bilingual
                            ru="ID элемента очереди:"
                            en="Queue item ID:"
                          />
                        </strong>{" "}
                        {product.id}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Штрихкод:"
                            en="Barcode:"
                          />
                        </strong>{" "}
                        {product.barcode}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Связанные штрихкоды:"
                            en="Related barcodes:"
                          />
                        </strong>{" "}
                        {product.barcodes?.length
                          ? product.barcodes.join(", ")
                          : product.barcode}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Wildberries chrtID:"
                            en="Wildberries chrtID:"
                          />
                        </strong>{" "}
                        {product.chrt_id}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Wildberries nmID:"
                            en="Wildberries nmID:"
                          />
                        </strong>{" "}
                        {product.nm_id ?? "Недоступно / Not available"}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Артикул продавца:"
                            en="Vendor code:"
                          />
                        </strong>{" "}
                        {product.vendor_code ?? "Недоступно / Not available"}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="ID склада:"
                            en="Warehouse ID:"
                          />
                        </strong>{" "}
                        {product.warehouse_id}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Запрошенное количество:"
                            en="Requested quantity:"
                          />
                        </strong>{" "}
                        {product.quantity}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Всего попыток:"
                            en="Total attempts:"
                          />
                        </strong>{" "}
                        {product.attempts}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Последний HTTP-статус:"
                            en="Last HTTP status:"
                          />
                        </strong>{" "}
                        {product.last_http_status ?? "Недоступно / Not available"}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Последняя попытка:"
                            en="Last attempt:"
                          />
                        </strong>{" "}
                        {formatDate(product.last_attempt_at)}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Последнее обновление:"
                            en="Last updated:"
                          />
                        </strong>{" "}
                        {formatDate(product.updated_at)}
                      </p>

                      <p>
                        <strong>
                          <Bilingual
                            ru="Причина ошибки:"
                            en="Failure reason:"
                          />
                        </strong>
                      </p>

                      <pre className="error-details">
                        {product.last_error || "Сообщение об ошибке не записано. / No error message recorded."}
                      </pre>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="monitoring-note">
                  Товары с окончательным статусом ошибки сейчас не зарегистрированы.
                  <br />
                  No permanently failed products are currently recorded.
                </p>
              )}

              <p className="monitoring-note">
                Этот список показывает товары со статусом очереди failed.
                <br />
                This list shows products whose queue status is failed.
                <br />
                Товары, ожидающие повторной попытки, отдельно отображаются в требовании 6.
                <br />
                Products waiting for another retry are shown separately in Requirement 6.
              </p>
            </div>

            {/* Account information */}
            <div className="dashboard-card">
              <h3>
                <Bilingual
                  ru="Информация об аккаунте"
                  en="Account Information"
                />
              </h3>

              <p>
                <strong>
                  <Bilingual ru="Имя пользователя:" en="Username:" />
                </strong>{" "}
                {user.username}
              </p>

              <p>
                <strong>
                  <Bilingual ru="Электронная почта:" en="Email:" />
                </strong>{" "}
                {user.email}
              </p>

              <p>
                <strong>
                  <Bilingual ru="ID пользователя:" en="User ID:" />
                </strong>{" "}
                {user.id}
              </p>

              <p>
                <strong>
                  <Bilingual
                    ru="Статус аккаунта:"
                    en="Account status:"
                  />
                </strong>{" "}
                {user.is_active
                  ? "Активен / Active"
                  : "Неактивен / Inactive"}
              </p>
            </div>
          </>
        )}
      </section>
    </main>
  );
}
