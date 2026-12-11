# Independent reference for the ClockBind Repair-Binding engine.
# Written from the definitions of the paper only (operator, repair, binding, verdicts); full enumeration.
library(jsonlite)
cases <- fromJSON("cases.json", simplifyVector = FALSE)
Tfun <- function(V, E, rho, isOR, R, d) {          # greatest fixed point from infinity, then max over R
  F <- rep(Inf, V)
  repeat {
    G <- F
    for (v in 1:V) {
      ins <- which(E[, v] == 1)
      tau <- vapply(ins, function(u) if (is.na(rho[u, v])) F[u] else min(F[u], rho[u, v]), numeric(1))
      G[v] <- if (isOR[v]) (if (length(ins)) min(tau) else Inf) else max(c(0, tau)) + d[v]
    }
    if (identical(G, F)) break
    F <- G
  }
  max(F[R])
}
out <- list()
for (ci in seq_along(cases)) {
  s <- cases[[ci]]
  cid <- vapply(s$clocks, function(c) c$id, ""); oid <- unlist(s$or_nodes); ids <- c(cid, oid)
  K <- length(cid); V <- length(ids); isOR <- c(rep(FALSE, K), rep(TRUE, V - K))
  E <- matrix(0, V, V); rho <- matrix(NA_real_, V, V)
  for (e in s$edges) { u <- match(e$from, ids); v <- match(e$to, ids); E[u, v] <- 1
    if (!is.null(e$release)) rho[u, v] <- e$release }
  R <- match(unlist(s$required), ids)
  a <- vapply(s$clocks, function(c) c$a, 0); b <- vapply(s$clocks, function(c) c$b, 0)
  l <- vapply(s$clocks, function(c) c$l, 0); u <- vapply(s$clocks, function(c) c$u, 0)
  Wset <- s$window[[1]]:s$window[[2]]; miss <- isTRUE(s$documented_miss)
  D <- as.matrix(expand.grid(lapply(1:K, function(j) a[j]:b[j])))
  Td <- apply(D, 1, function(d) Tfun(V, E, rho, isOR, R, c(d, rep(0, V - K))))
  for (k in 1:K) {
    allb <- TRUE; anyb <- FALSE; anystate <- FALSE
    for (i in 1:nrow(D)) for (h in l[k]:u[k]) {
      dr <- D[i, ]; dr[k] <- min(dr[k], h); Ts <- Tfun(V, E, rho, isOR, R, c(dr, rep(0, V - K)))
      for (W in Wset) { if (miss && !(Td[i] > W)) next
        anystate <- TRUE; bind <- (Td[i] > W) && (Ts <= W); allb <- allb && bind; anyb <- anyb || bind } }
    verdict <- if (!anystate) "Inconsistent evidence" else if (allb) "Binding" else if (anyb) "Undetermined" else "Cannot bind"
    out[[length(out) + 1]] <- data.frame(case = ci, clock = cid[k], verdict = verdict)
  }
}
res <- do.call(rbind, out)
write.csv(res, "expected.csv", row.names = FALSE)
cat("clock cases:", nrow(res), "\n"); print(table(res$verdict)); cat(R.version.string, "\n")
