import { createContext } from "react";
import type { Show } from "../../lib/types";

export const LibrarySizingContext = createContext<Show[] | null>(null);
