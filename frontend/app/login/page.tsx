"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Brand } from "@/components/brand";
import { api } from "@/lib/api";

const schema = z.object({ email: z.email(), password: z.string().min(1, "Enter your password").max(128) });

export default function Login() {
  const [error, setError] = useState("");
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  return <main className="signin">
    <section className="signin-intro">
      <Brand variant="full" />
      <div><h1>Find your next opportunity.</h1>
        <p>Discover relevant jobs, understand how you match, and prepare applications you can review before sending.</p></div>
      <div className="signin-note"><ShieldCheck size={18} /> Self-hosted workspace</div>
    </section>
    <section className="signin-content"><div className="signin-form">
      <h2>Sign in</h2><p className="muted">Use your workspace credentials to continue.</p>
      <form className="form" onSubmit={handleSubmit(async (values) => {
        setError("");
        try {
          await api("/auth/login", { method: "POST", body: JSON.stringify(values) });
          // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- Reset client state at the session boundary.
          window.location.assign("/");
        } catch (problem) {
          setError(problem instanceof Error ? problem.message : "Sign-in failed.");
        }
      })}>
        <label>Email address<input type="email" placeholder="you@example.com" autoComplete="email" {...register("email")} />
          {formState.errors.email && <span className="field-error">{formState.errors.email.message}</span>}</label>
        <label>Password<input type="password" autoComplete="current-password" {...register("password")} />
          {formState.errors.password && <span className="field-error">{formState.errors.password.message}</span>}</label>
        {error && <p role="alert" className="notice error">{error}</p>}
        <button className="button primary" disabled={formState.isSubmitting}>
          {formState.isSubmitting ? "Signing in…" : "Sign in"} <ArrowRight size={17} />
        </button>
      </form>
    </div></section>
  </main>;
}
