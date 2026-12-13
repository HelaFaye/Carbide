// carbide-proxmox-inventory performs read-only Proxmox inventory from the
// Carbide management environment. It has no guest lifecycle operations.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"log"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"github.com/HelaFaye/Carbide/server/proxmox"
)

func main() {
	if os.Geteuid() == 0 {
		log.Fatal("refusing to run as root; use an unprivileged Carbide management identity")
	}
	apiURL := flag.String("api-url", "https://127.0.0.1:8006", "PVE API HTTPS origin")
	tokenID := flag.String("token-id", "", "non-secret PVE API token ID (user@realm!token)")
	tokenFile := flag.String("token-file", "", "protected file containing only the PVE token secret")
	caFile := flag.String("ca-file", "", "optional PEM CA bundle for the PVE API certificate")
	flag.Parse()

	if *tokenFile == "" {
		if directory := os.Getenv("CREDENTIALS_DIRECTORY"); directory != "" {
			*tokenFile = filepath.Join(directory, "pve-api-token")
		}
	}
	if *tokenID == "" || *tokenFile == "" {
		flag.Usage()
		log.Fatal("both --token-id and --token-file (or systemd CREDENTIALS_DIRECTORY) are required")
	}
	client, err := proxmox.New(proxmox.Config{
		BaseURL: *apiURL, TokenID: *tokenID, TokenFile: *tokenFile, CAFile: *caFile,
	})
	if err != nil {
		log.Fatalf("PVE client configuration rejected: %v", err)
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	ctx, cancel := context.WithTimeout(ctx, 2*time.Minute)
	defer cancel()

	inventory, err := client.Inventory(ctx)
	if err != nil {
		log.Fatalf("PVE inventory request failed: %v", err)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(inventory); err != nil {
		log.Fatalf("write inventory JSON: %v", err)
	}
	if inventory.HasErrors() {
		log.Print("PVE inventory is partial; inspect per-node errors in the JSON output")
		os.Exit(2)
	}
}
