"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, Compass, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api } from "@/lib/api";

const schema = z.object({ email: z.email(), password: z.string().min(1, "Enter your password").max(128) });

export default function Login() {
  const [error, setError] = useState("");
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  return <main className="signin">
    <section className="signin-intro">
      <div className="brand"><span className="brand-icon"><Compass size={22} /></span> CareerPilot <small>AI</small></div>
      <div><p className="eyebrow">PERSONAL WORKSPACE</p><h1>Your career, in focus.</h1>
        <p>Set up your candidate profile, manage documents, and keep track of your career operations in one private workspace.</p></div>
      <div className="signin-note"><ShieldCheck size={18} /> Self-hosted workspace</div>
    </section>
    <section className="signin-content"><div className="signin-form">
      <p className="eyebrow">CAREERPILOT AI</p><h2>Sign in</h2><p className="muted">Use your workspace credentials to continue.</p>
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
