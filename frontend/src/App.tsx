import { useAppView } from "./appView";
import { SolaraEchoView } from "./solaraecho/SolaraEchoView";

function App() {
  const view = useAppView();
  if (view === "solaraecho") {
    return <SolaraEchoView />;
  }
  return <SolaraEchoView />;
}

export default App;
