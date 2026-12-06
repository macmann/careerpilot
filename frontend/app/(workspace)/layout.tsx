import { redirect } from "next/navigation";
import { getIdentity } from "@/lib/server";
import { Shell } from "@/components/shell";

export default async function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  let identity;
  try {
    identity = await getIdentity();
  } catch {
    return <main className="service-error"><h1>Workspace unavailable</h1>
      <p>Session verification failed. Reload the page when the backend is available.</p></main>;
  }
  if (!identity) redirect("/login");
  return <Shell initialIdentity={identity}>{children}</Shell>;
}
