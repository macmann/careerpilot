import { notFound } from "next/navigation";
import { Section } from "@/components/workspace";
import { navigation } from "@/lib/navigation";

export default async function Page({ params }: { params: Promise<{ section: string }> }) {
  const { section } = await params;
  if (!navigation.some((item) => item.path === `/${section}`)) notFound();
  return <Section section={section} />;
}
