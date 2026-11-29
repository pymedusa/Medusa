import { useQuery } from "@tanstack/react-query";
import { statsHandlerGet0Options } from "../generated/@tanstack/react-query.gen";

export function useStatistics() {
  return useQuery(statsHandlerGet0Options());
}
