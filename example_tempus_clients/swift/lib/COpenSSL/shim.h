/* The OpenSSL headers the Swift TEMPUS extension uses. Declarations only: no code.
   tempus/2 takes from OpenSSL: ML-KEM-1024 and ML-DSA-87 (evp.h, with params.h and core_names.h for the context string
   of a signature and for a key made from a seed), SHA-512 and AES-256-GCM (evp.h), HMAC (hmac.h), random bytes
   (rand.h), and the reading and writing of a key file (pem.h, bio.h). Nothing of TLS or X.509. */
#include <openssl/evp.h>
#include <openssl/err.h>
#include <openssl/params.h>
#include <openssl/core_names.h>
#include <openssl/hmac.h>
#include <openssl/rand.h>
#include <openssl/pem.h>
#include <openssl/bio.h>
