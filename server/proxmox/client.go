// Package proxmox provides a read-only, least-privilege client for the
// Proxmox VE management API. It is deliberately separate from the inference
// gateway and exposes no guest mutation or shell operations.
package proxmox

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	defaultTimeout = 10 * time.Second
	maxResponse    = 4 << 20
)

var (
	nodeNamePattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$`)
	tokenIDPattern  = regexp.MustCompile(`^[A-Za-z0-9._-]+@[A-Za-z0-9._-]+![A-Za-z0-9._-]+$`)
)

type Config struct {
	BaseURL   string
	TokenID   string
	TokenFile string
	CAFile    string
	Timeout   time.Duration
}

type Client struct {
	base  *url.URL
	token string
	http  *http.Client
}

type Version struct {
	Version string `json:"version"`
	Release string `json:"release"`
	RepoID  string `json:"repoid"`
}

type Node struct {
	Node    string  `json:"node"`
	Status  string  `json:"status"`
	CPU     float64 `json:"cpu"`
	MaxCPU  int     `json:"maxcpu"`
	Mem     int64   `json:"mem"`
	MaxMem  int64   `json:"maxmem"`
	Disk    int64   `json:"disk"`
	MaxDisk int64   `json:"maxdisk"`
}

type Guest struct {
	VMID     int     `json:"vmid"`
	Name     string  `json:"name"`
	Status   string  `json:"status"`
	Template int     `json:"template"`
	CPU      float64 `json:"cpu"`
	Mem      int64   `json:"mem"`
	MaxMem   int64   `json:"maxmem"`
}

type Storage struct {
	Storage string `json:"storage"`
	Type    string `json:"type"`
	Status  string `json:"status"`
	Active  int    `json:"active"`
	Enabled int    `json:"enabled"`
	Used    int64  `json:"used"`
	Total   int64  `json:"total"`
	Avail   int64  `json:"avail"`
}

func readSecret(file string) (string, error) {
	if strings.TrimSpace(file) == "" {
		return "", errors.New("PVE token file is required")
	}
	info, err := os.Lstat(file)
	if err != nil {
		return "", fmt.Errorf("inspect PVE token file: %w", err)
	}
	if !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 {
		return "", errors.New("PVE token path must be a regular non-symlink file")
	}
	if info.Mode().Perm()&0o077 != 0 {
		return "", errors.New("PVE token file must not be group/world accessible")
	}
	f, err := os.Open(file)
	if err != nil {
		return "", fmt.Errorf("open PVE token file: %w", err)
	}
	defer f.Close()
	opened, err := f.Stat()
	if err != nil || !os.SameFile(info, opened) {
		return "", errors.New("PVE token file changed while opening")
	}
	b, err := io.ReadAll(io.LimitReader(f, 4097))
	if err != nil {
		return "", fmt.Errorf("read PVE token file: %w", err)
	}
	if len(b) > 4096 {
		return "", errors.New("PVE token file is too large")
	}
	secret := strings.TrimSpace(string(b))
	if len(secret) < 32 || len(secret) > 256 {
		return "", errors.New("PVE token secret must contain 32 to 256 characters")
	}
	for _, r := range secret {
		if r < 0x21 || r > 0x7e {
			return "", errors.New("PVE token secret must be printable non-space ASCII")
		}
	}
	return secret, nil
}

func New(cfg Config) (*Client, error) {
	if !tokenIDPattern.MatchString(cfg.TokenID) {
		return nil, errors.New("PVE token ID must be a user@realm!token identifier")
	}
	secret, err := readSecret(cfg.TokenFile)
	if err != nil {
		return nil, err
	}
	u, err := url.Parse(cfg.BaseURL)
	if err != nil || u.Scheme != "https" || u.Host == "" || u.User != nil ||
		u.RawQuery != "" || u.Fragment != "" || (u.Path != "" && u.Path != "/") {
		return nil, errors.New("PVE API base URL must be an HTTPS origin without credentials, path, query or fragment")
	}
	host := u.Hostname()
	if host == "" || strings.ContainsAny(host, "\r\n") {
		return nil, errors.New("invalid PVE API host")
	}
	if _, port, splitErr := net.SplitHostPort(u.Host); splitErr == nil {
		p, parseErr := strconv.Atoi(port)
		if parseErr != nil || p < 1 || p > 65535 {
			return nil, errors.New("PVE API port must be between 1 and 65535")
		}
	} else if net.ParseIP(host) == nil && !strings.Contains(host, ".") {
		return nil, errors.New("PVE API host must be a DNS name or IP address")
	}
	timeout := cfg.Timeout
	if timeout == 0 {
		timeout = defaultTimeout
	}
	if timeout < time.Second || timeout > 2*time.Minute {
		return nil, errors.New("PVE API timeout must be between 1 second and 2 minutes")
	}
	tlsConfig := &tls.Config{MinVersion: tls.VersionTLS12}
	if cfg.CAFile != "" {
		pemBytes, err := os.ReadFile(cfg.CAFile)
		if err != nil {
			return nil, fmt.Errorf("read PVE CA file: %w", err)
		}
		roots, err := x509.SystemCertPool()
		if err != nil || roots == nil {
			roots = x509.NewCertPool()
		}
		if !roots.AppendCertsFromPEM(pemBytes) {
			return nil, errors.New("PVE CA file contains no valid certificates")
		}
		tlsConfig.RootCAs = roots
	}
	transport := &http.Transport{
		Proxy:                 nil,
		TLSClientConfig:       tlsConfig,
		DialContext:           (&net.Dialer{Timeout: 5 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		TLSHandshakeTimeout:   5 * time.Second,
		ResponseHeaderTimeout: timeout,
		IdleConnTimeout:       30 * time.Second,
	}
	return &Client{
		base:  u,
		token: "PVEAPIToken=" + cfg.TokenID + "=" + secret,
		http: &http.Client{
			Transport: transport,
			Timeout:   timeout,
			CheckRedirect: func(*http.Request, []*http.Request) error {
				return http.ErrUseLastResponse
			},
		},
	}, nil
}

func validNode(node string) bool { return nodeNamePattern.MatchString(node) }

func (c *Client) get(ctx context.Context, endpoint string, out any) error {
	u := *c.base
	u.Path = path.Join("/api2/json", endpoint)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, u.String(), nil)
	if err != nil {
		return fmt.Errorf("create PVE API request: %w", err)
	}
	req.Header.Set("Authorization", c.token)
	req.Header.Set("Accept", "application/json")
	resp, err := c.http.Do(req)
	if err != nil {
		return fmt.Errorf("PVE API request failed: %w", err)
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, maxResponse+1))
	if err != nil {
		return fmt.Errorf("read PVE API response: %w", err)
	}
	if len(body) > maxResponse {
		return errors.New("PVE API response exceeds 4 MiB limit")
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return fmt.Errorf("PVE API returned HTTP %d", resp.StatusCode)
	}
	if !strings.HasPrefix(strings.ToLower(resp.Header.Get("Content-Type")), "application/json") {
		return errors.New("PVE API returned a non-JSON response")
	}
	var envelope struct {
		Data json.RawMessage `json:"data"`
	}
	if err := json.Unmarshal(body, &envelope); err != nil {
		return fmt.Errorf("decode PVE API envelope: %w", err)
	}
	if len(envelope.Data) == 0 || bytes.Equal(envelope.Data, []byte("null")) {
		return errors.New("PVE API response has no data field")
	}
	if err := json.Unmarshal(envelope.Data, out); err != nil {
		return fmt.Errorf("decode PVE API data: %w", err)
	}
	return nil
}

func (c *Client) Version(ctx context.Context) (Version, error) {
	var result Version
	err := c.get(ctx, "version", &result)
	return result, err
}

func (c *Client) Nodes(ctx context.Context) ([]Node, error) {
	var result []Node
	err := c.get(ctx, "nodes", &result)
	return result, err
}

func (c *Client) Guests(ctx context.Context, node, kind string) ([]Guest, error) {
	if !validNode(node) {
		return nil, errors.New("invalid PVE node name")
	}
	if kind != "qemu" && kind != "lxc" {
		return nil, errors.New("guest kind must be qemu or lxc")
	}
	var result []Guest
	err := c.get(ctx, "nodes/"+url.PathEscape(node)+"/"+kind, &result)
	return result, err
}

func (c *Client) Storage(ctx context.Context, node string) ([]Storage, error) {
	if !validNode(node) {
		return nil, errors.New("invalid PVE node name")
	}
	var result []Storage
	err := c.get(ctx, "nodes/"+url.PathEscape(node)+"/storage", &result)
	return result, err
}


type NodeInventory struct {
	Node    Node      `json:"node"`
	QEMU    []Guest   `json:"qemu"`
	LXC     []Guest   `json:"lxc"`
	Storage []Storage `json:"storage"`
	Errors  []string  `json:"errors"`
}

type Inventory struct {
	Version Version         `json:"version"`
	Nodes   []NodeInventory `json:"nodes"`
}

func (i Inventory) HasErrors() bool {
	for _, node := range i.Nodes {
		if len(node.Errors) != 0 {
			return true
		}
	}
	return false
}

// Inventory returns a read-only snapshot. Offline nodes are retained in the
// result with an error instead of causing the rest of the cluster inventory
// to be discarded. Per-node endpoint failures are likewise reported locally.
func (c *Client) Inventory(ctx context.Context) (Inventory, error) {
	version, err := c.Version(ctx)
	if err != nil {
		return Inventory{}, err
	}
	nodes, err := c.Nodes(ctx)
	if err != nil {
		return Inventory{}, err
	}
	result := Inventory{Version: version, Nodes: make([]NodeInventory, 0, len(nodes))}
	for _, node := range nodes {
		item := NodeInventory{
			Node: node, QEMU: []Guest{}, LXC: []Guest{},
			Storage: []Storage{}, Errors: []string{},
		}
		if node.Status != "online" {
			item.Errors = append(item.Errors, "node is not online")
			result.Nodes = append(result.Nodes, item)
			continue
		}
		if item.QEMU, err = c.Guests(ctx, node.Node, "qemu"); err != nil {
			item.Errors = append(item.Errors, "qemu inventory: "+err.Error())
		}
		if item.LXC, err = c.Guests(ctx, node.Node, "lxc"); err != nil {
			item.Errors = append(item.Errors, "lxc inventory: "+err.Error())
		}
		if item.Storage, err = c.Storage(ctx, node.Node); err != nil {
			item.Errors = append(item.Errors, "storage inventory: "+err.Error())
		}
		result.Nodes = append(result.Nodes, item)
	}
	return result, nil
}
