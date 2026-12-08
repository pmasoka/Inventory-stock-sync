
"use client";

import { useState, FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { apiRequest } from "@/lib/api";
import { saveToken } from "@/lib/auth";

interface AuthFormProps {
  mode: "login" | "register";
}

interface TokenResponse {
  access_token: string;
  token_type: string;
}

export default function AuthForm({ mode }: AuthFormProps) {
  const router = useRouter();

  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [loading, setLoading] = useState(false);

  const isRegister = mode === "register";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    setError("");
    setSuccess("");
    setLoading(true);

    try {
      if (isRegister) {
        await apiRequest("/api/v1/auth/register", {
          method: "POST",
          body: JSON.stringify({ username, email, password }),
        });

        setSuccess("Регистрация прошла успешно! Теперь вы можете войти. / Registration successful! You can now log in.");
        setUsername("");
        setEmail("");
        setPassword("");
      } else {
        const data = await apiRequest<TokenResponse>(
          "/api/v1/auth/login",
          {
            method: "POST",
            body: JSON.stringify({ email, password }),
          }
        );

        saveToken(data.access_token);
        router.replace("/dashboard");
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Произошла ошибка. / Something went wrong."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-card">
        <div className="brand">
          <div className="brand-icon">W</div>
          <span>Wildberries Sync</span>
        </div>

        <h1>
          {isRegister
            ? "Создать аккаунт / Create your account"
            : "С возвращением! / Welcome back!"}
        </h1>

        <p className="auth-description">
          {isRegister
            ? "Зарегистрируйтесь для управления синхронизацией остатков Wildberries. / Register to manage your Wildberries stock synchronization."
            : "Войдите, чтобы открыть панель управления синхронизацией остатков. / Sign in to access your stock synchronization dashboard."}
        </p>

        {error && <div className="message error-message">{error}</div>}
        {success && <div className="message success-message">{success}</div>}

        <form onSubmit={handleSubmit}>
          {isRegister && (
            <div className="form-group">
              <label htmlFor="username">
                Имя пользователя / Username
              </label>
              <input
                id="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Введите имя пользователя / Enter your username"
                minLength={3}
                maxLength={50}
                required
              />
            </div>
          )}

          <div className="form-group">
            <label htmlFor="email">
              Электронная почта / Email address
            </label>
            <input
              id="email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              required
            />
          </div>

          <div className="form-group">
            <label htmlFor="password">
              Пароль / Password
            </label>
            <input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Введите пароль / Enter your password"
              minLength={8}
              maxLength={128}
              required
            />
          </div>

          <button className="auth-button" disabled={loading}>
            {loading
              ? "Пожалуйста, подождите... / Please wait..."
              : isRegister
                ? "Создать аккаунт / Create account"
                : "Войти / Sign in"}
          </button>
        </form>

        <p className="auth-footer">
          {isRegister
            ? "Уже есть аккаунт? / Already have an account?"
            : "Нет аккаунта? / Don't have an account?"}{" "}
          <Link href={isRegister ? "/login" : "/register"}>
            {isRegister
              ? "Войти / Sign in"
              : "Создать аккаунт / Create account"}
          </Link>
        </p>
      </section>
    </main>
  );
}
