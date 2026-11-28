import { RecordTable } from "../../components/RecordTable";
import { useExistingImportTable } from "./use-existing-import-table";
export function ExistingImportTable(props: Parameters<typeof useExistingImportTable>[0]) {
  const table = useExistingImportTable(props);
  return <RecordTable table={table} caption="Existing show directories" />;
}
