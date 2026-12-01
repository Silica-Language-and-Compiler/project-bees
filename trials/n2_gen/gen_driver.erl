%% B3 bees_gen: the stock Erlang side of trials/n2_gen (the installed OTP's erl). Started by tools/n2_gen.py as
%% `erl -sname stock@localhost -setcookie <cookie> -kernel net_ticktime 8 -kernel inet_dist_use_interface {127,0,0,1}` with
%% ERL_EPMD_PORT pointing at the trial's private EPMD. Every line it prints starts "stock:" and is deterministic.
%%
%% The module is also the callback module of the stock node's two gen_servers, which BEES calls and casts:
%%   kv    {put, K, V} answers the old value of K (0 when none), {get, K} its value (-1 when none); a cast #{op := bump, n := N}
%%         adds N to apple, #{op := finish} tells the driver BEES has finished its script (the driver prints it)
%%   slow  N (milliseconds) sleeps N and answers N; it tells the driver what it was asked first
-module(gen_driver).
-behaviour(gen_server).
-export([gen_both/1]).
-export([init/1, handle_call/3, handle_cast/2, handle_info/2]).

out(Fmt, Args) -> io:format(Fmt ++ "~n", Args).

%% ---- the stock node's gen_servers
init({kv, Main}) -> {ok, {kv, Main, #{}}};
init({slow, Main}) -> {ok, {slow, Main}}.

handle_call({put, K, V}, _From, {kv, Main, M}) ->
    out("stock: kv call put ~p ~p", [K, V]),
    {reply, maps:get(K, M, 0), {kv, Main, M#{K => V}}};
handle_call({get, K}, _From, {kv, Main, M}) ->
    out("stock: kv call get ~p", [K]),
    {reply, maps:get(K, M, -1), {kv, Main, M}};
handle_call(N, _From, {slow, Main} = S) when is_integer(N) ->
    out("stock: slow call ~p ms", [N]),
    Main ! {slow, N},
    timer:sleep(N),
    {reply, N, S}.

handle_cast(#{op := bump, n := N}, {kv, Main, M}) ->
    out("stock: kv cast bump ~p", [N]),
    {noreply, {kv, Main, M#{apple => maps:get(apple, M, 0) + N}}};
handle_cast(#{op := finish}, {kv, Main, M}) ->
    Main ! finish,              % printed by the driver: BEES sends it beside its last call to slow, so the two may come in either order
    {noreply, {kv, Main, M}}.

handle_info(_, S) -> {noreply, S}.

%% a call that is expected to time out: its result, or timeout
call_or_timeout(Dest, Req, Ms) ->
    try gen_server:call(Dest, Req, Ms) catch exit:{timeout, _} -> timeout end.

%% ---- the scenario: inbound calls and casts to BEES, then BEES's outbound script against kv and slow
gen_both(Bees) ->
    Main = self(),
    {ok, _} = gen_server:start({local, kv}, ?MODULE, {kv, Main}, []),
    {ok, _} = gen_server:start({local, slow}, ?MODULE, {slow, Main}, []),
    out("stock: ping ~s -> ~p", [Bees, net_adm:ping(Bees)]),
    timer:sleep(1000),          % let the kernel's own nodeup traffic (rex, global) pass first, so the audit order is stable
    Counter = {counter, Bees},
    out("stock: call counter {add, 2} -> ~p", [gen_server:call(Counter, {add, 2})]),
    out("stock: call counter {add, 5} -> ~p", [gen_server:call(Counter, {add, 5})]),
    out("stock: call counter {get, 0} -> ~p", [gen_server:call(Counter, {get, 0})]),
    ok = gen_server:cast(Counter, #{op => hi, n => 1}),
    out("stock: cast counter #{op => hi, n => 1}", []),
    timer:sleep(300),
    out("stock: call echo <<\"hello\">> -> ~p", [gen_server:call({echo, Bees}, <<"hello">>)]),
    out("stock: call inbox (a plain process) -> ~p", [call_or_timeout({inbox, Bees}, #{op => hi, n => 9}, 1000)]),
    ok = gen_server:cast({echo, Bees}, #{op => hi, n => 4}),
    out("stock: cast echo (call-only) #{op => hi, n => 4}", []),
    timer:sleep(300),
    {inbox, Bees} ! #{op => plain, n => 2},
    out("stock: sent inbox ! #{op => plain, n => 2}", []),
    timer:sleep(300),
    ok = gen_server:cast({inbox, Bees}, #{op => viacast, n => 3}),
    out("stock: cast inbox #{op => viacast, n => 3}", []),
    timer:sleep(300),
    out("stock: call counter {mul, 3} (an atom BEES does not know) -> ~p", [call_or_timeout(Counter, {mul, 3}, 1000)]),
    {inbox, Bees} ! #{op => go, n => 0},
    out("stock: sent inbox ! #{op => go, n => 0}: BEES calls kv and slow", []),
    receive finish -> ok after 30000 -> out("stock: no finish from BEES", []), halt(1) end,
    wait_slow(30000),
    out("stock: kv got the cast finish and slow the call of 30000 ms; halting while that call waits", []),
    erlang:halt(0).

%% wait until slow has been asked for N ms (the earlier requests are passed over)
wait_slow(N) ->
    receive {slow, N} -> ok; {slow, _} -> wait_slow(N) after 30000 -> out("stock: slow was not asked for ~p", [N]), halt(1) end.
