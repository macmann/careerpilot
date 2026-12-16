import { notFound, redirect } from "next/navigation";
import { Section } from "@/components/workspace";
import { navigation } from "@/lib/navigation";

export default async function Page({ params, searchParams }: { searchParams: Promise<{ tab?: string }>; params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (section === "profile" && (await searchParams).tab === "onboarding") redirect("/setup");
  if (!navigation.some((item) => item.path === `/${section}`)) notFound();
  return <Section section={section} />;
}
