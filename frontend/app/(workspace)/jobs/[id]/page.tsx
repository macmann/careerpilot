import { notFound } from "next/navigation";
import { VacancyDetails } from "@/components/jobs";

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[\da-f-]{36}$/i.test(id)) notFound();
  return <VacancyDetails id={id} />;
}
