import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib/api";
export function ShowQuality({ values }: { values: number[] }) {
  const qualities = useQuery({
    queryKey: ["quality-constants"],
    queryFn: () =>
      api<{ qualities: { values: { value: number; name: string }[] } }>("config/consts"),
  });
  return (
    <span className="show-quality">
      {values
        .map(
          (value) =>
            qualities.data?.qualities?.values.find((item) => item.value === value)?.name ?? value,
        )
        .join(", ")}
    </span>
  );
}
