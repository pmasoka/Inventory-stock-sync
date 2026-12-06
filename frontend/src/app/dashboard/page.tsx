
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

export default function DashboardPage() {
  const router = useRouter();

  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    async function loadUser() {
      const token = getToken();

      if (!token) {
        router.replace("/login");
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

        setUser(currentUser);
      } catch (err) {
        setError(
          err instanceof Error
            ? err.message
            : "Unable to load your account."
        );

        clearToken();
        router.replace("/login");
      } finally {
        setLoading(false);
      }
    }

    loadUser();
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

        <div className="dashboard-card">
          <h3>Stock Synchronization</h3>
          <p>
            Your stock synchronization tools will appear here.
          </p>
        </div>
      </section>
    </main>
  );
}
