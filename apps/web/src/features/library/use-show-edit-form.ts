import { useForm } from "@tanstack/react-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { api } from "../../lib/api";
import { queryKeys } from "../../lib/query-keys";
import { json, type LibraryShow } from "./library-data";
import {
  showEditDefaults,
  showEditSchema,
  words,
  type ShowEditDraft,
  type ShowEditSettings,
} from "./show-edit-data";
export function useShowEditForm(show: LibraryShow) {
  const client = useQueryClient();
  const settings = useQuery({
    queryKey: ["configuration"],
    queryFn: () => api<ShowEditSettings>("config"),
  });
  const save = useMutation({
    mutationFn: (draft: ShowEditDraft) => {
      const {
        language,
        requiredWords,
        ignoredWords,
        requiredWordsExclude,
        ignoredWordsExclude,
        blacklist,
        whitelist,
        allowed,
        preferred,
        ...config
      } = draft;
      return api(
        `series/${show.id.slug}`,
        json("PATCH", {
          language,
          config: {
            ...config,
            airdateOffset: Number(config.airdateOffset),
            qualities: { allowed, preferred },
            release: {
              requiredWords: words(requiredWords),
              ignoredWords: words(ignoredWords),
              requiredWordsExclude,
              ignoredWordsExclude,
              blacklist: words(blacklist),
              whitelist: words(whitelist),
            },
          },
        }),
      );
    },
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: queryKeys.show({ slug: show.id.slug }) }),
        client.invalidateQueries({ queryKey: ["shows"] }),
      ]);
    },
  });
  const form = useForm({
    defaultValues: { draft: showEditDefaults(show) },
    validators: { onChange: z.object({ draft: showEditSchema }) },
    onSubmit: async ({ value }) => {
      await save.mutateAsync(value.draft);
    },
  });
  return { form, save, settings };
}
