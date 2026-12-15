import { useQuery } from "@tanstack/react-query";
import { PAPER_QUERY, PAPER_UI, paperApi } from "./paper";

export function usePaperRisk() {
  return useQuery({
    queryKey: [...PAPER_QUERY, "risk"],
    queryFn: ({ signal }) => paperApi.risk(signal),
    refetchInterval: PAPER_UI.riskPollMs,
  });
}
