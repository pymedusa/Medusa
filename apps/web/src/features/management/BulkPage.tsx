import { MassUpdatePage } from "./MassUpdatePage";
import { MassEditPage } from "./MassEditPage";
export function BulkPage({ edit = false }: { edit?: boolean }) {
  return edit ? <MassEditPage /> : <MassUpdatePage />;
}
