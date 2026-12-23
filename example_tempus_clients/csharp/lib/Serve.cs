// A usable example, to be used carefully. See README.md in the directory above.
//
// Calls between tempus nodes (milestone T9; development-plan/tempus-design.md sections 7, 9, 17.5 and 17.8; the owner's
// rulings OQ-26 and NQ-24 to NQ-29 of 2026-11-30). What a tempus node that serves calls needs besides the node itself:
//
//   PermissionSpec   what a peer of one type may call here: none, any, or per module (design 11: the forms of
//                    edge_spec, bridge_spec and sentinel_spec). On a tempus node only edge_spec may be other than none
//                    (ruling NQ-26); on a sentinel all three are none (NQ-27). TempusConfig holds the three.
//   ForbiddenGuard   SEMP's default deny map and BEES's own namespaces (src/trust/bees_trust_guard.silica), the same list
//                    with the same rule: applied before the permission spec, the arity not consulted.
//   ExportedFunction, CallTable   the functions the node's application exports to tempus nodes, with an optional check
//                    of their arguments (the role of the generated MFA table, tools/bees_trust_gen.py mfa), and the atoms
//                    the program holds besides tempus/2's and TRUST's (a Silica program's own atoms file).
//   ServeLimits      the bounds the application passes when it starts the node to serve (ruling NQ-29, as a bridge's,
//                    ruling OQ-25): no defaults, each refused above its literal ceiling of design 17.5.
//   ServeTable       the per-peer table and the checks of a call or cast, in the order, with the words and the audit
//                    events of the table actor of src/tempus/bees_tempus_bridge.silica (tbr). The events keep their
//                    bridge_ names on a tempus node (ruling NQ-29): they are the events of the one table actor, whichever
//                    node runs it.
//
// The node (Node.cs) runs a ServeTable on its own thread, tells its application every admitted request
// (NodeEvent.CallRequest) and sends the one answer. Nothing here dials, listens or reads a clock: the node passes its
// clock (whole seconds) and a ServeTable reads milliseconds from the function it was given.
using System;
using System.Collections.Generic;
using System.Linq;

namespace Bees.Tempus
{
    /// <summary>
    /// What an admitted peer of one type may call: None (the default of every type), Any, or Modules (each module with
    /// any function, or with listed function and arity pairs). The forms of a TRUST whitelist entry's permission spec.
    /// </summary>
    public sealed class PermissionSpec
    {
        public static readonly PermissionSpec None = new PermissionSpec(0, null);
        public static readonly PermissionSpec Any = new PermissionSpec(1, null);

        readonly int kind;
        // a module's set null: any function of it
        readonly Dictionary<string, HashSet<(string, int)>> modules;

        PermissionSpec(int kind, Dictionary<string, HashSet<(string, int)>> modules) { this.kind = kind; this.modules = modules; }

        /// <summary>
        /// A spec of modules: each entry a module and its functions as (function, arity) pairs, or null for any function
        /// of that module. A module named twice, an empty name or an arity outside 0 to 255 throws ArgumentException.
        /// An empty list permits nothing, and is still not None (as tools/bees_tempus_conf.py reads `[]`).
        /// </summary>
        public static PermissionSpec Modules(IEnumerable<(string Module, IEnumerable<(string Function, int Arity)> Functions)> entries)
        {
            var o = new Dictionary<string, HashSet<(string, int)>>();
            foreach (var (m, fs) in entries)
            {
                if (string.IsNullOrEmpty(m)) throw new ArgumentException("a spec entry names a module");
                if (o.ContainsKey(m)) throw new ArgumentException("module " + m + " named twice");
                HashSet<(string, int)> set = null;
                if (fs != null)
                {
                    set = new HashSet<(string, int)>();
                    foreach (var (f, a) in fs)
                    {
                        if (string.IsNullOrEmpty(f) || a < 0 || a > 255) throw new ArgumentException("a function entry is {Fun, Arity} with 0 =< Arity =< 255");
                        set.Add((f, a));
                    }
                }
                o[m] = set;
            }
            return new PermissionSpec(2, o);
        }

        public bool IsNone => kind == 0;

        /// <summary>Whether m:f/a is permitted (bees_tempus_spec@permitted's by_type).</summary>
        public bool Permits(string m, string f, int a)
        {
            if (kind == 0) return false;
            if (kind == 1) return true;
            return modules.TryGetValue(m, out var set) && (set == null || set.Contains((f, a)));
        }
    }

    /// <summary>
    /// The forbidden guard of src/trust/bees_trust_guard.silica, applied to every call and cast before the permission
    /// spec: whole modules, erlang functions of every arity, and the trust_, semp_, tempus_, bees_ and trpc prefixes.
    /// </summary>
    public static class ForbiddenGuard
    {
        static readonly string[] Prefixes = { "trust_", "semp_", "tempus_", "bees_", "trpc" };
        static readonly HashSet<string> Modules = new HashSet<string>
        {
            "unicode", "erl_parse", "erl_scan", "erl_eval", "epp", "compile", "code", "rpc", "erpc", "trpc", "erl_ddll", "os", "file", "filelib",
            "filename", "disk_log", "dets", "mnesia", "gen_tcp", "gen_udp", "ssl", "inet", "inet_tcp", "inet_udp", "ssh", "inets", "httpd", "httpc",
            "socket", "http_uri", "init", "persistent_term", "global", "net_adm", "net_kernel", "pg", "sys", "dbg", "logger", "gen_server", "gen_statem",
            "gen_fsm", "gen_event", "supervisor", "supervisor_bridge", "application", "ets", "prim_file", "prim_inet", "erl_prim_loader", "zip",
            "erl_tar", "zlib", "re", "io", "io_lib", "timer"
        };
        static readonly HashSet<string> Erlang = new HashSet<string>
        {
            "list_to_atom", "list_to_existing_atom", "binary_to_atom", "binary_to_existing_atom", "binary_to_term", "load_nif", "open_port",
            "port_command", "ports", "port_info", "port_control", "halt", "system_flag", "garbage_collect", "apply", "spawn", "spawn_link",
            "spawn_monitor", "spawn_opt", "send", "exit", "trace", "trace_pattern", "system_monitor", "system_profile", "loaded", "preloaded",
            "process_flag", "group_leader", "process_info", "processes", "register", "unregister", "registered", "whereis", "set_cookie",
            "system_info", "statistics", "send_after", "start_timer", "cancel_timer"
        };

        public static bool Forbidden(string m, string f) =>
            Prefixes.Any(p => m.StartsWith(p, StringComparison.Ordinal)) || Modules.Contains(m) || (m == "erlang" && Erlang.Contains(f));
    }

    /// <summary>
    /// One function the application exports to tempus nodes. CheckArgs (null: none) judges the decoded arguments as the
    /// MFA table's types do: null when they are accepted, else the reason in one word (the audit line says
    /// "M:F/A: args refused WHY"). Run is what BEES runs for the application's answer Run() (CallRequest.Run): its
    /// value is the call's result; an exception fails only that request.
    /// </summary>
    public sealed class ExportedFunction
    {
        public string Module { get; }
        public string Function { get; }
        public int Arity { get; }
        public Func<IReadOnlyList<Term>, string> CheckArgs { get; }
        public Func<IReadOnlyList<Term>, Term> Run { get; }

        public ExportedFunction(string module, string function, int arity, Func<IReadOnlyList<Term>, string> checkArgs, Func<IReadOnlyList<Term>, Term> run)
        {
            if (string.IsNullOrEmpty(module) || string.IsNullOrEmpty(function)) throw new ArgumentException("a function has a module and a name");
            if (arity < 0 || arity > 255) throw new ArgumentException("an arity is 0 to 255");
            Module = module; Function = function; Arity = arity; CheckArgs = checkArgs; Run = run ?? throw new ArgumentNullException(nameof(run));
        }

        /// <summary>"m:f/arity".</summary>
        public string Mfa => Module + ":" + Function + "/" + Arity;
    }

    /// <summary>
    /// The functions a tempus node's application exports to other tempus nodes, and the atoms the node holds besides
    /// those of tempus/2 and TRUST: every module and function name of the table and the names in `atoms` (the atoms its
    /// arguments and results may carry). A frame that names any other atom is refused by the node's walk as
    /// unknown_atom, as a Silica program refuses an atom it does not hold.
    /// </summary>
    public sealed class CallTable
    {
        public IReadOnlyList<ExportedFunction> Functions { get; }
        public ISet<string> Atoms { get; }

        public CallTable(IEnumerable<ExportedFunction> functions, IEnumerable<string> atoms = null)
        {
            Functions = (functions ?? throw new ArgumentNullException(nameof(functions))).ToList();
            if (Functions.Any(x => x == null)) throw new ArgumentException("a function of the table is null");
            if (Functions.GroupBy(x => x.Mfa).Any(g => g.Count() > 1)) throw new ArgumentException("a function is exported twice");
            var held = new HashSet<string>();
            foreach (var x in Functions) { held.Add(x.Module); held.Add(x.Function); }
            foreach (var a in atoms ?? Array.Empty<string>()) if (!string.IsNullOrEmpty(a)) held.Add(a);
            Atoms = held;
        }

        /// <summary>The function exported as m:f/a, or null (bees_trust_mfa@slot_of: "not in the program").</summary>
        public ExportedFunction Find(string m, string f, int a) => Functions.FirstOrDefault(x => x.Module == m && x.Function == f && x.Arity == a);
    }

    /// <summary>
    /// The bounds of a node that serves calls, passed by its application (ruling NQ-29; a bridge's, ruling OQ-25): the
    /// score limit, the per-peer table's size, the requests per peer per interval and the interval in ms, the requests in
    /// flight per peer and in total, and the call timeout in ms. No defaults; Why() refuses a value outside its bounds,
    /// never clamped.
    /// </summary>
    public sealed class ServeLimits
    {
        public long ScoreLimit { get; }
        public long TableSize { get; }
        public long Rate { get; }
        public long RateIntervalMs { get; }
        public long InflightPerPeer { get; }
        public long InflightTotal { get; }
        public long CallTimeoutMs { get; }

        public ServeLimits(long scoreLimit, long tableSize, long rate, long rateIntervalMs, long inflightPerPeer, long inflightTotal, long callTimeoutMs)
        {
            ScoreLimit = scoreLimit; TableSize = tableSize; Rate = rate; RateIntervalMs = rateIntervalMs; InflightPerPeer = inflightPerPeer;
            InflightTotal = inflightTotal; CallTimeoutMs = callTimeoutMs;
        }

        /// <summary>Why these bounds are refused, or null: bees_tempus_bridge@lim_why, in its order and with its words.</summary>
        public string Why()
        {
            if (ScoreLimit < 0) return "score_limit is below 0";
            if (TableSize < 1 || TableSize > 4096) return "table_size is not 1 to 4096";
            if (Rate < 1 || Rate > 1000000) return "rate is not 1 to 1000000";
            if (RateIntervalMs < 1 || RateIntervalMs > 3600000) return "rate_interval_ms is not 1 to 3600000";
            if (InflightPerPeer < 1 || InflightPerPeer > 64) return "inflight_per_peer is not 1 to 64";
            if (InflightTotal < 1 || InflightTotal > 64) return "inflight_total is not 1 to 64";
            if (CallTimeoutMs < 1 || CallTimeoutMs > 3600000) return "call_timeout_ms is not 1 to 3600000";
            return null;
        }
    }

    /// <summary>The start of a node that serves calls was refused before the node itself was looked at: the line "serve: boot refused: WHY".</summary>
    public sealed class ServeRefused : Exception
    {
        public string Why { get; }
        public ServeRefused(string why) : base("serve: boot refused: " + why) { Why = why; }
    }

    /// <summary>A request the table admitted: the node hands it to its application, which answers it exactly once.</summary>
    public sealed class AdmittedRequest
    {
        public byte[] PeerId { get; internal set; }
        public int Cid { get; internal set; }
        /// <summary>"call" or "cast".</summary>
        public string Kind { get; internal set; }
        public byte[] ReqId { get; internal set; }
        public ExportedFunction Function { get; internal set; }
        public IReadOnlyList<Term> Args { get; internal set; }
        public string Mfa => Function.Mfa;
    }

    /// <summary>
    /// The per-peer table of a node that serves calls and its checks (the table actor of
    /// src/tempus/bees_tempus_bridge.silica). One thread uses it: the node's. Each refusal writes one audit line
    /// "[tempus audit] EVENT peer=ID16 WHAT aCID" and, when it counts, a bridge_score line; the caller then closes the
    /// connection with no reply. The checks, in order: the peer's score above the limit (bridge_refused, no change), the
    /// requests in flight in total (bridge_busy, no change), the peer's in flight (bridge_inflight, +1), the peer's rate
    /// in its interval (bridge_rate, +1), TRUST's request check (protocol_error, +1), the forbidden guard (forbidden_mfa,
    /// +1), the permission spec of the peer's type (permission_denied, +1), the function in the table
    /// (permission_denied "M:F/A is not in the program", +1), its arguments (protocol_error "M:F/A: args refused WHY",
    /// +1). An entry lives until its peer's token expires; when the table is full the entry whose token expires first
    /// is dropped (bridge_table_full).
    /// </summary>
    public sealed class ServeTable
    {
        sealed class Peer { public string Key; public byte[] Id; public long Exp, Sc, W0, Wn, Inf; }

        readonly List<Peer> tab = new List<Peer>();
        long tot;
        readonly ServeLimits lim;
        readonly CallTable table;
        readonly Func<string, PermissionSpec> specOf;
        readonly Action<string> say;
        readonly Func<long> nowMs;

        /// <summary>specOf: the permission spec of a peer type ("tempus_edge" ...); say: where the lines go; nowMs: a monotonic clock in ms (the rate's).</summary>
        public ServeTable(ServeLimits limits, CallTable table, Func<string, PermissionSpec> specOf, Action<string> say, Func<long> nowMs)
        {
            string why = (limits ?? throw new ArgumentNullException(nameof(limits))).Why();
            if (why != null) throw new ArgumentException(why);
            lim = limits; this.table = table ?? throw new ArgumentNullException(nameof(table)); this.specOf = specOf; this.say = say; this.nowMs = nowMs;
        }

        /// <summary>The requests admitted and not yet answered.</summary>
        public long InFlight => tot;

        /// <summary>The score of a peer the table holds, or null.</summary>
        public long? ScoreOf(byte[] id) => Find(Hex.Of(id))?.Sc;

        /// <summary>The number of peers the table holds.</summary>
        public int Count => tab.Count;

        void Audit(byte[] id, string ev, string what, int cid) => say("[tempus audit] " + ev + " peer=" + Hex.Of(id, 8) + " " + what + " a" + cid);

        Peer Find(string key) => tab.FirstOrDefault(p => p.Key == key);

        // the entries whose token has expired leave (not one with a request in flight), one line each, the last first
        void Prune(long now, int cid)
        {
            for (int i = tab.Count - 1; i >= 0; i--)
            {
                var p = tab[i];
                if (now >= p.Exp && p.Inf == 0)
                {
                    Audit(p.Id, "bridge_forgot", "its token has expired", cid);
                    tab.RemoveAt(i);
                }
            }
        }

        // the entry of id: found (its expiry the later of the two), or new (the table full: the entry whose token expires first is dropped)
        Peer EntryOf(byte[] id, long exp, long ms, int cid)
        {
            string key = Hex.Of(id);
            var p = Find(key);
            if (p != null) { if (exp > p.Exp) p.Exp = exp; return p; }
            var n = new Peer { Key = key, Id = id, Exp = exp, Sc = 0, W0 = ms, Wn = 0, Inf = 0 };
            if (tab.Count >= lim.TableSize)
            {
                Peer o = null;
                foreach (var q in tab) if (o == null || q.Exp < o.Exp) o = q;
                Audit(o.Id, "bridge_table_full", "dropped: its token expires first", cid);
                tab.Remove(o);
            }
            tab.Add(n);
            return n;
        }

        AdmittedRequest Refuse(Peer p, string ev, string what, int up, int cid)
        {
            p.Sc += up;
            Audit(p.Id, ev, what, cid);
            if (up > 0) Audit(p.Id, "bridge_score", "raised to " + p.Sc + " by " + ev, cid);
            return null;
        }

        /// <summary>
        /// A call or cast of an admitted peer (its descriptor and the type in its token), on the accepted connection cid,
        /// at the node's clock `now` (whole seconds): the admitted request, or null when it was refused (the lines are
        /// written; close with no reply). The frame was walked by the node with its term_depth_max before (ruling NQ-28),
        /// so the request check here walks with the ceiling.
        /// </summary>
        public AdmittedRequest Request(byte[] body, Descriptor peer, string peerTyp, int cid, long now)
        {
            long exp;
            try { exp = Frames.ReadToken(peer.Token).Exp; } catch (Refused) { exp = 0; }
            long ms = nowMs();
            Prune(now, cid);
            var p = EntryOf(peer.Id, exp, ms, cid);
            if (p.Sc > lim.ScoreLimit) return Refuse(p, "bridge_refused", "score " + p.Sc + " is above the limit " + lim.ScoreLimit, 0, cid);
            if (tot >= lim.InflightTotal) return Refuse(p, "bridge_busy", "the bridge's requests in flight are at their bound", 0, cid);
            if (p.Inf >= lim.InflightPerPeer) return Refuse(p, "bridge_inflight", "the peer's requests in flight are at their bound", 1, cid);
            if (ms - p.W0 >= lim.RateIntervalMs) { p.W0 = ms; p.Wn = 0; }
            if (p.Wn >= lim.Rate) return Refuse(p, "bridge_rate", "more than " + lim.Rate + " requests in " + lim.RateIntervalMs + " ms", 1, cid);
            p.Wn += 1;
            var r = NodeChecks.ParseRequest(body, NodeChecks.DepthCeiling, table.Atoms);
            if (r.Code != 0) return Refuse(p, "protocol_error", r.What, 1, cid);
            if (ForbiddenGuard.Forbidden(r.M, r.F)) return Refuse(p, "forbidden_mfa", r.Mfa, 1, cid);
            var spec = specOf?.Invoke(peerTyp) ?? PermissionSpec.None;
            if (!spec.Permits(r.M, r.F, r.A)) return Refuse(p, "permission_denied", r.Mfa, 1, cid);
            var fn = table.Find(r.M, r.F, r.A);
            if (fn == null) return Refuse(p, "permission_denied", r.Mfa + " is not in the program", 1, cid);
            IReadOnlyList<Term> args;
            string bad = ArgsOf(r.ArgsSpan, out args) ?? Judge(fn, args);
            if (bad != null) return Refuse(p, "protocol_error", r.Mfa + ": args refused " + bad, 1, cid);
            Audit(p.Id, "bridge_admitted", r.Kind + " " + r.Mfa, cid);
            p.Inf += 1;
            tot += 1;
            return new AdmittedRequest { PeerId = p.Id, Cid = cid, Kind = r.Kind, ReqId = r.ReqId, Function = fn, Args = args };
        }

        // the arguments decoded in TRUST's profile: null and the list, or the decoder's reason
        static string ArgsOf(byte[] span, out IReadOnlyList<Term> args)
        {
            args = null;
            var one = new byte[1 + span.Length];
            one[0] = 131;
            Buffer.BlockCopy(span, 0, one, 1, span.Length);
            try
            {
                var t = Etf.Decode(one, NodeChecks.DepthCeiling + 1, Etf.FrameMax, EtfProfile.Trust);
                if (!(t is TList l)) return "bad_tag";
                args = l.Items;
                return null;
            }
            catch (Refused e) { return e.Why; }
        }

        static string Judge(ExportedFunction fn, IReadOnlyList<Term> args)
        {
            if (fn.CheckArgs == null) return null;
            try { return fn.CheckArgs(args); }
            catch (Exception) { return "bad_variant"; }
        }

        /// <summary>
        /// An admitted request's outcome, told once: how 0 it was answered (reply: the result frame of a call; null for a
        /// cast, which closes with no reply), 1 the function failed, 2 it took longer than the call timeout. Writes the
        /// line and the score's line, and returns what the connection sends: the reply, or null to close with no reply.
        /// </summary>
        public byte[] Outcome(AdmittedRequest a, int how, byte[] reply)
        {
            var p = Find(Hex.Of(a.PeerId));
            long had = p?.Sc ?? 0;
            long sc = how == 0 ? Math.Max(had - 1, 0) : had + 1;
            string ev = how == 0 ? "bridge_done" : how == 1 ? "user_code_error" : "timeout";
            string what = how == 0 ? (reply != null && reply.Length > 0 ? "answered" : "the cast ran") : how == 1 ? "the function failed" : "the call took longer than call_timeout_ms";
            Audit(a.PeerId, ev, what, a.Cid);
            if (sc != had) Audit(a.PeerId, "bridge_score", (how == 0 ? "lowered to " : "raised to ") + sc, a.Cid);
            if (p != null) { p.Sc = sc; p.Inf = Math.Max(p.Inf - 1, 0); }
            tot = Math.Max(tot - 1, 0);
            return how == 0 && reply != null && reply.Length > 0 ? reply : null;
        }

        /// <summary>
        /// Ruling NQ-19: the node's connection refused this accepted peer before or instead of a request (ev: its audit
        /// event). verified: the peer's descriptor once the producer's signature on its token had verified; else null,
        /// and id is the peer's id alone (the SHA-512 of the key of its handshake). The score rises by one; a peer the table
        /// does not hold gets an entry only on a verified token.
        /// </summary>
        public void ConnRefused(string ev, byte[] id, Descriptor verified, int cid, long now)
        {
            long exp = 0;
            if (verified != null)
            {
                id = verified.Id;
                try { exp = Frames.ReadToken(verified.Token).Exp; } catch (Refused) { exp = 0; }
            }
            Prune(now, cid);
            if (id == null || id.Length == 0) return;
            var had = Find(Hex.Of(id));
            if (had == null && verified == null) return;
            var p = verified != null ? EntryOf(id, exp, nowMs(), cid) : had;
            p.Sc += 1;
            Audit(p.Id, "bridge_score", "raised to " + p.Sc + " by " + ev, cid);
        }
    }
}
