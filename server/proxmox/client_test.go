package proxmox

import (
	"context"
	"encoding/pem"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const tokenSecret = "0123456789abcdef0123456789abcdef"

func testClient(t *testing.T, handler http.Handler) (*Client, *httptest.Server) {
	t.Helper()
	server := httptest.NewTLSServer(handler)
	t.Cleanup(server.Close)
	dir := t.TempDir()
	token := filepath.Join(dir, "pve-token")
	if err := os.WriteFile(token, []byte(tokenSecret+"\n"), 0600); err != nil { t.Fatal(err) }
	cert := server.Certificate()
	ca := filepath.Join(dir, "ca.pem")
	if err := os.WriteFile(ca, pem.EncodeToMemory(&pem.Block{Type:"CERTIFICATE", Bytes:cert.Raw}), 0600); err != nil { t.Fatal(err) }
	client, err := New(Config{BaseURL:server.URL, TokenID:"carbide@pve!readonly", TokenFile:token, CAFile:ca})
	if err != nil { t.Fatal(err) }
	return client, server
}

func TestReadOnlyInventoryEndpointsAndTokenIsolation(t *testing.T) {
	client, _ := testClient(t, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet { t.Errorf("unexpected method %s", r.Method) }
		if got := r.Header.Get("Authorization"); got != "PVEAPIToken=carbide@pve!readonly="+tokenSecret {
			t.Errorf("wrong PVE token header")
		}
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/api2/json/version":
			_, _ = w.Write([]byte(`{"data":{"version":"9.3","release":"9.3.1","repoid":"test"}}`))
		case "/api2/json/nodes":
			_, _ = w.Write([]byte(`{"data":[{"node":"pve1","status":"online","maxcpu":16,"maxmem":34359738368}]}`))
		case "/api2/json/nodes/pve1/lxc":
			_, _ = w.Write([]byte(`{"data":[{"vmid":101,"name":"mi50-worker","status":"running"}]}`))
		case "/api2/json/nodes/pve1/qemu":
			_, _ = w.Write([]byte(`{"data":[{"vmid":102,"name":"management","status":"running"}]}`))
		case "/api2/json/nodes/pve1/storage":
			_, _ = w.Write([]byte(`{"data":[{"storage":"local-lvm","type":"lvmthin","status":"available","total":1000,"avail":700}]}`))
		default:
			http.NotFound(w,r)
		}
	}))
	ctx := context.Background()
	version, err := client.Version(ctx)
	if err != nil || version.Version != "9.3" { t.Fatalf("version=%+v err=%v",version,err) }
	nodes, err := client.Nodes(ctx)
	if err != nil || len(nodes)!=1 || nodes[0].Node!="pve1" { t.Fatalf("nodes=%+v err=%v",nodes,err) }
	lxc, err := client.Guests(ctx,"pve1","lxc")
	if err != nil || len(lxc)!=1 || lxc[0].VMID!=101 { t.Fatalf("lxc=%+v err=%v",lxc,err) }
	qemu, err := client.Guests(ctx,"pve1","qemu")
	if err != nil || len(qemu)!=1 || qemu[0].VMID!=102 { t.Fatalf("qemu=%+v err=%v",qemu,err) }
	storage, err := client.Storage(ctx,"pve1")
	if err != nil || len(storage)!=1 || storage[0].Avail!=700 { t.Fatalf("storage=%+v err=%v",storage,err) }
}

func TestRejectsUnsafeConfigurationAndCredentials(t *testing.T) {
	dir := t.TempDir()
	token := filepath.Join(dir,"token")
	if err:=os.WriteFile(token,[]byte(tokenSecret),0644);err!=nil{t.Fatal(err)}
	for _, cfg := range []Config{
		{BaseURL:"http://pve.example:8006",TokenID:"carbide@pve!ro",TokenFile:token},
		{BaseURL:"https://pve.example:8006/api2/json",TokenID:"carbide@pve!ro",TokenFile:token},
		{BaseURL:"https://pve.example:8006",TokenID:"carbide@pve!ro",TokenFile:token},
		{BaseURL:"https://user:pass@pve.example:8006",TokenID:"carbide@pve!ro",TokenFile:token},
	} {
		if _,err:=New(cfg);err==nil { t.Fatalf("accepted unsafe config: %+v",cfg) }
	}
	if err:=os.Chmod(token,0600);err!=nil{t.Fatal(err)}
	if _,err:=New(Config{BaseURL:"https://pve.example:8006",TokenID:"bad\nheader",TokenFile:token});err==nil{t.Fatal("accepted token ID with newline")}
	link:=filepath.Join(dir,"link")
	if err:=os.Symlink(token,link);err!=nil{t.Fatal(err)}
	if _,err:=New(Config{BaseURL:"https://pve.example:8006",TokenID:"carbide@pve!ro",TokenFile:link});err==nil{t.Fatal("accepted symlink token")}
	if _,err:=New(Config{BaseURL:"https://pve.example:8006",TokenID:"carbide@pve!ro",TokenFile:token,Timeout:time.Millisecond});err==nil{t.Fatal("accepted too-short timeout")}
}

func TestRejectsRedirectAndMalformedAPIResponse(t *testing.T) {
	client, _ := testClient(t,http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
		http.Redirect(w,r,"https://attacker.invalid/collect",http.StatusFound)
	}))
	if _,err:=client.Nodes(context.Background());err==nil || !strings.Contains(err.Error(),"302"){t.Fatalf("redirect not rejected: %v",err)}
}
func TestGuestNameValidation(t *testing.T) {
	for _, node:=range []string{"","../pve","pve/../../x","pve one","-bad"}{
		if validNode(node){t.Errorf("accepted node %q",node)}
	}
	if !validNode("pve-01.example"){t.Fatal("rejected valid node name")}
}


func TestInventoryAggregatesOnlineNodesAndRetainsOfflineNodes(t *testing.T) {
	client, _ := testClient(t, http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/api2/json/version":
			_, _ = w.Write([]byte(`{"data":{"version":"9.3","release":"9.3.1","repoid":"test"}}`))
		case "/api2/json/nodes":
			_, _ = w.Write([]byte(`{"data":[{"node":"pve1","status":"online"},{"node":"pve2","status":"offline"}]}`))
		case "/api2/json/nodes/pve1/qemu", "/api2/json/nodes/pve1/lxc", "/api2/json/nodes/pve1/storage":
			_, _ = w.Write([]byte(`{"data":[]}`))
		default:
			http.Error(w, "unexpected request", http.StatusNotFound)
		}
	}))
	inventory, err := client.Inventory(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if inventory.Version.Version != "9.3" || len(inventory.Nodes) != 2 {
		t.Fatalf("unexpected inventory: %+v", inventory)
	}
	if !inventory.HasErrors() {
		t.Fatal("offline node was not reported as a partial inventory error")
	}
	if len(inventory.Nodes[0].Errors) != 0 {
		t.Fatalf("online node had errors: %+v", inventory.Nodes[0].Errors)
	}
	if len(inventory.Nodes[1].Errors) != 1 || inventory.Nodes[1].Errors[0] != "node is not online" {
		t.Fatalf("offline node was not retained safely: %+v", inventory.Nodes[1])
	}
}
