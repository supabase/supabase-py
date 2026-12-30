# Changelog

## [3.0.0-a9](https://github.com/supabase/supabase-py/compare/v3.0.0-a8...v3.0.0-a9) (2026-12-30)


### Bug Fixes

* **auth:** notify only password_recovery for an implicit recovery callback ([#2337](https://github.com/supabase/supabase-py/issues/2337)) ([a588d6e](https://github.com/supabase/supabase-py/commit/a588d6eeec8c555f6cfdaa706dcdd55d63c0c771))
* **typegen:** turn off protected namespaces of models with a model_dump or model_validate field ([#2331](https://github.com/supabase/supabase-py/issues/2331)) ([3a997c9](https://github.com/supabase/supabase-py/commit/3a997c93c0155f35b1f622cad565430abb92f698))
* **utils:** keep the pending carriage return of the sse decoder over an empty piece ([#2335](https://github.com/supabase/supabase-py/issues/2335)) ([d18a0ae](https://github.com/supabase/supabase-py/commit/d18a0ae403f9a73b8dbd367ace5aaf35f6ec3de2))


### Documentation

* **typegen:** document that multi-dimensional arrays are typed one level deep ([#2330](https://github.com/supabase/supabase-py/issues/2330)) ([be74f2d](https://github.com/supabase/supabase-py/commit/be74f2d012401046b4b38dfaa972181fcee68e5e))

## [3.0.0-a8](https://github.com/supabase/supabase-py/compare/v3.0.0-a7...v3.0.0-a8) (2026-12-29)


### ⚠ BREAKING CHANGES

* **auth:** default the standalone auth clients to the pkce flow ([#2322](https://github.com/supabase/supabase-py/issues/2322))

### Features

* **realtime:** make RealtimeClient an async context manager and rename timeout to request_timeout ([#2319](https://github.com/supabase/supabase-py/issues/2319)) ([c4e45d2](https://github.com/supabase/supabase-py/commit/c4e45d2019a560f54965733e7f4210f6f371305e))


### Bug Fixes

* **auth:** default the standalone auth clients to the pkce flow ([#2322](https://github.com/supabase/supabase-py/issues/2322)) ([206b3df](https://github.com/supabase/supabase-py/commit/206b3dff7645434996d87a451f1b6d1b3719f0d0))
* **auth:** notify MFA_CHALLENGE_VERIFIED from challenge_and_verify ([#2307](https://github.com/supabase/supabase-py/issues/2307)) ([a9555d9](https://github.com/supabase/supabase-py/commit/a9555d945eeca398fd9c57fd5e7ed92b8986f4a6))
* **auth:** only check that admin ids are a single path segment ([#2324](https://github.com/supabase/supabase-py/issues/2324)) ([0d7d374](https://github.com/supabase/supabase-py/commit/0d7d3745dacd82687df3f9569396e8787811d3ae))
* **auth:** reset the refresh retry counter when a session is saved ([#2303](https://github.com/supabase/supabase-py/issues/2303)) ([1f28546](https://github.com/supabase/supabase-py/commit/1f2854668294beed4f7ca2f86a8bf3a81891600f))
* **auth:** share an async refresh in flight only for the same refresh token ([#2308](https://github.com/supabase/supabase-py/issues/2308)) ([7ed2041](https://github.com/supabase/supabase-py/commit/7ed2041c5e29414562951218f72b545f4a8f2d9b))
* **postgrest:** make schema keyword-only in AsyncPostgrestClient ([#2318](https://github.com/supabase/supabase-py/issues/2318)) ([b31f457](https://github.com/supabase/supabase-py/commit/b31f457f37c9d06e5c6badeeef85a30e98051188))
* **postgrest:** quote a typed embed is_null key read as a request option ([#2313](https://github.com/supabase/supabase-py/issues/2313)) ([d38e593](https://github.com/supabase/supabase-py/commit/d38e5931fc5a94c07158db4d313e1eb09f261fa9))
* **postgrest:** replace the columns on a second select() ([#2329](https://github.com/supabase/supabase-py/issues/2329)) ([e9344ff](https://github.com/supabase/supabase-py/commit/e9344ff4bc61c7387e3f996acc3d2eb85de0955c))
* **storage:** leave the vectors delete batch size to the service ([#2323](https://github.com/supabase/supabase-py/issues/2323)) ([18e86a7](https://github.com/supabase/supabase-py/commit/18e86a78a8c7a274de1b095cdd96ddb89c4405d3))
* **storage:** leave upload content_type and cache_control defaults to the service ([#2304](https://github.com/supabase/supabase-py/issues/2304)) ([e646363](https://github.com/supabase/supabase-py/commit/e646363fcd29252c64b08ae1ead85a3ac52122c8))
* **storage:** send a max-age cache_control of resumable_upload as seconds ([#2306](https://github.com/supabase/supabase-py/issues/2306)) ([9a40c2f](https://github.com/supabase/supabase-py/commit/9a40c2feab544c59a9b260846e08195f6160acdc))
* **supabase:** align the constructor arguments of the standalone sub-clients ([#2320](https://github.com/supabase/supabase-py/issues/2320)) ([6bd73e6](https://github.com/supabase/supabase-py/commit/6bd73e6bd52609c4a8f794e9fbcbb3bc2c115b52))
* **supabase:** build X-Client-Info with the shared client headers helper ([#2321](https://github.com/supabase/supabase-py/issues/2321)) ([4a74cc6](https://github.com/supabase/supabase-py/commit/4a74cc65e27f8706c8b3ecbdd9ec5fc814a57bdb))
* **supabase:** re-export every storage and realtime error and ChannelStates ([#2315](https://github.com/supabase/supabase-py/issues/2315)) ([aac5286](https://github.com/supabase/supabase-py/commit/aac528623a345a1338e2d9a70be1fcb60392238d))
* **typegen:** offer no read_only on functions with array arguments ([#2328](https://github.com/supabase/supabase-py/issues/2328)) ([036d9a7](https://github.com/supabase/supabase-py/commit/036d9a70c1f3c4f869690eca58c95f68e2c8d052))
* **utils:** keep repeated response headers in the aiohttp adapter ([#2316](https://github.com/supabase/supabase-py/issues/2316)) ([a6c96ae](https://github.com/supabase/supabase-py/commit/a6c96ae9d04e5cdd1153c44046d7e48a031c11c3))
* **utils:** treat an empty header or query value as present ([#2317](https://github.com/supabase/supabase-py/issues/2317)) ([0a64bcd](https://github.com/supabase/supabase-py/commit/0a64bcd0efb7920a41eb3606b7a6b4613102feab))

## [3.0.0-a7](https://github.com/supabase/supabase-py/compare/v3.0.0-a6...v3.0.0-a7) (2026-12-21)


### Features

* **postgrest:** decode pgvector columns into a Vector type ([#2282](https://github.com/supabase/supabase-py/issues/2282)) ([379a1a3](https://github.com/supabase/supabase-py/commit/379a1a3fbd9e25fa8b1ee1edd2856c152fa13b4d))
* **typegen:** generate range and multirange columns as typed Range values ([#2283](https://github.com/supabase/supabase-py/issues/2283)) ([fa3ec88](https://github.com/supabase/supabase-py/commit/fa3ec88d466c5082670e16788a3367dd212b607b))


### Bug Fixes

* **postgrest:** join chained order() calls into one order parameter ([#2287](https://github.com/supabase/supabase-py/issues/2287)) ([b7584f6](https://github.com/supabase/supabase-py/commit/b7584f6795fd68f42121f58faf9ff02afe838e59))
* **postgrest:** send a list operand as an array literal ([#2296](https://github.com/supabase/supabase-py/issues/2296)) ([09168cd](https://github.com/supabase/supabase-py/commit/09168cda0baa9b60795c041b3a7b854edd6309cf))
* **realtime:** keep the streams going when a message fails to validate ([#2290](https://github.com/supabase/supabase-py/issues/2290)) ([6fc14d0](https://github.com/supabase/supabase-py/commit/6fc14d02a74a5bd4ac4524a4dcd5c262e09ec901))
* **realtime:** remove a channel the server closes or that fails to join ([#2291](https://github.com/supabase/supabase-py/issues/2291)) ([649e575](https://github.com/supabase/supabase-py/commit/649e5759e5010e70e76841475f6b473050012646))
* **storage:** send non-numeric cache_control of uploads as given ([#2297](https://github.com/supabase/supabase-py/issues/2297)) ([dce7c0b](https://github.com/supabase/supabase-py/commit/dce7c0bbe47845327ef13e7658ceca5f2f769d61))
* **storage:** send the current headers from kept vectors and analytics clients ([#2298](https://github.com/supabase/supabase-py/issues/2298)) ([c1d3c84](https://github.com/supabase/supabase-py/commit/c1d3c84d5422060f0e669264e20356f46f5713cf))
* **supabase:** send the current session token from kept schema clients and queries ([#2288](https://github.com/supabase/supabase-py/issues/2288)) ([a196386](https://github.com/supabase/supabase-py/commit/a19638649deba5c97ad56adef066bb0eecdb65d9))
* **typegen:** read infinity in date and timestamp columns ([#2294](https://github.com/supabase/supabase-py/issues/2294)) ([8baab0b](https://github.com/supabase/supabase-py/commit/8baab0b10a6128bbba09e68ee1f3d53e323f8e46))
* **typegen:** write the generated module as utf-8 ([#2293](https://github.com/supabase/supabase-py/issues/2293)) ([5736f00](https://github.com/supabase/supabase-py/commit/5736f00da0aa267879fbbf4fa3e110324d820b78))


### Documentation

* **examples:** add an attachment scan worker traced with opentelemetry to the taskboard ([#2274](https://github.com/supabase/supabase-py/issues/2274)) ([bd5f178](https://github.com/supabase/supabase-py/commit/bd5f178688952935cd703d24d41cae612c9c1818))
* **examples:** show presence, auth admin and archiving in the taskboard ([#2280](https://github.com/supabase/supabase-py/issues/2280)) ([7e06d03](https://github.com/supabase/supabase-py/commit/7e06d0379d49f674a5ecb4bd876b3a998709163f))
* fill migration guide gaps found migrating modularrsi ([#2285](https://github.com/supabase/supabase-py/issues/2285)) ([0e7d8bd](https://github.com/supabase/supabase-py/commit/0e7d8bd9dcf4d8043459dcd860d60a04f3ffebbd))
* fill migration guide gaps found migrating savehub ([#2284](https://github.com/supabase/supabase-py/issues/2284)) ([24c3a5e](https://github.com/supabase/supabase-py/commit/24c3a5e353939ae19e519a1a55789ded4c7f4727))
* **supabase:** document that the client constructors need an http_session ([#2281](https://github.com/supabase/supabase-py/issues/2281)) ([19a76a7](https://github.com/supabase/supabase-py/commit/19a76a7805da3fce59fe0f3cb78eb605e6c11cec))
* **typegen:** explain the rollout order for a new enum value ([#2292](https://github.com/supabase/supabase-py/issues/2292)) ([d184894](https://github.com/supabase/supabase-py/commit/d1848941f87e30fcb5ca121235131cf92fc8a6b3))

## [3.0.0-a6](https://github.com/supabase/supabase-py/compare/v3.0.0-a5...v3.0.0-a6) (2026-12-17)


### Features

* **supabase:** expose the auth admin client as auth_admin ([#2270](https://github.com/supabase/supabase-py/issues/2270)) ([11f153b](https://github.com/supabase/supabase-py/commit/11f153b7c76f00c10cad9046e5b6ce9e2d507351))


### Bug Fixes

* **postgrest:** quote filter columns that match query parameters ([#2276](https://github.com/supabase/supabase-py/issues/2276)) ([0d74e26](https://github.com/supabase/supabase-py/commit/0d74e267ffe45f3fa7b7e9914ca5e37a039b2a1b))


### Documentation

* **examples:** add time tracking and a signed in sync cli to the taskboard ([#2263](https://github.com/supabase/supabase-py/issues/2263)) ([7b975e0](https://github.com/supabase/supabase-py/commit/7b975e0d2b786f330bce47a49c13c32fe42e1ea3))
* fill migration guide gaps found migrating aitino ([#2264](https://github.com/supabase/supabase-py/issues/2264)) ([b4c7a69](https://github.com/supabase/supabase-py/commit/b4c7a6998d0674851396448f5c53f7554bd22d85))
* restructure the migration guide ([#2266](https://github.com/supabase/supabase-py/issues/2266)) ([5a875dc](https://github.com/supabase/supabase-py/commit/5a875dc21390b52e21e0c176cab17baba2bee2c4))
* state the python 3.12 minimum in the migration guide ([#2267](https://github.com/supabase/supabase-py/issues/2267)) ([ed6ef76](https://github.com/supabase/supabase-py/commit/ed6ef761097c1b2c935e866dc7fec0c03cafcc0f))
* **storage:** document the renamed path argument of list() in the migration guide ([#2268](https://github.com/supabase/supabase-py/issues/2268)) ([4b8a3a6](https://github.com/supabase/supabase-py/commit/4b8a3a6e2a09ccc3573c64fe5f5e09286a1000b4))
* tell agents to write no code comments and brief docstrings ([#2277](https://github.com/supabase/supabase-py/issues/2277)) ([fa4b65b](https://github.com/supabase/supabase-py/commit/fa4b65b7f8cdc48bc38fb12ee7ca5614d26f7fba))

## [3.0.0-a5](https://github.com/supabase/supabase-py/compare/v3.0.0-a4...v3.0.0-a5) (2026-12-16)


### ⚠ BREAKING CHANGES

* **auth:** type nbf as int and drop the unused auth claim on JWTPayload ([#2256](https://github.com/supabase/supabase-py/issues/2256))

### Features

* **auth:** add sign_in_with_web3 ([#2253](https://github.com/supabase/supabase-py/issues/2253)) ([44cb5a4](https://github.com/supabase/supabase-py/commit/44cb5a44a37ec0453377df0b14ee3e4fc2596013))
* **auth:** type the standard access token claims on JWTPayload ([#2258](https://github.com/supabase/supabase-py/issues/2258)) ([ba28e4b](https://github.com/supabase/supabase-py/commit/ba28e4ba23c15b74655e5d27bc26a3185e515ad6))
* **postgrest:** name the common error codes ([#2261](https://github.com/supabase/supabase-py/issues/2261)) ([cfb1ff6](https://github.com/supabase/supabase-py/commit/cfb1ff60e95a24f8d0b4259fe4eb684b6c1ab783))
* **postgrest:** record a client span and request duration per call ([#2251](https://github.com/supabase/supabase-py/issues/2251)) ([98d6287](https://github.com/supabase/supabase-py/commit/98d628719668a0be894ba41eaa615af6d07a4140))


### Bug Fixes

* **auth:** type nbf as int and drop the unused auth claim on JWTPayload ([#2256](https://github.com/supabase/supabase-py/issues/2256)) ([b8424b5](https://github.com/supabase/supabase-py/commit/b8424b5cec15da6f33b86b171ce51fb9db12ba60))
* **typegen:** name one schema in the singular in the module docstring ([#2260](https://github.com/supabase/supabase-py/issues/2260)) ([695a87c](https://github.com/supabase/supabase-py/commit/695a87cbf2a26c7011fc39aa5d17f3876bf61fe6))


### Documentation

* fill migration guide gaps found migrating openthoughts-agent ([#2257](https://github.com/supabase/supabase-py/issues/2257)) ([35cdb7a](https://github.com/supabase/supabase-py/commit/35cdb7ae0e46ca8550f8ad8620c1cd1b2908ee05))

## [3.0.0-a4](https://github.com/supabase/supabase-py/compare/v3.0.0-a3...v3.0.0-a4) (2026-12-15)


### Features

* **auth:** add passkey and admin passkey apis ([#2229](https://github.com/supabase/supabase-py/issues/2229)) ([f84f0be](https://github.com/supabase/supabase-py/commit/f84f0be1f1b7e8b432e3cbac048efd1298781cba))
* **realtime:** add typed broadcasts() and postgres_changes() streams to the channel ([#2248](https://github.com/supabase/supabase-py/issues/2248)) ([fd79941](https://github.com/supabase/supabase-py/commit/fd7994132fff6479cf15352f2f70a289e3f79bf5))


### Bug Fixes

* **auth:** try every pending pkce flow and expire flows after an hour ([#2242](https://github.com/supabase/supabase-py/issues/2242)) ([c154648](https://github.com/supabase/supabase-py/commit/c15464850722e4f9644f9d308d3af5ab3916f672))
* **postgrest:** quote an empty string in in_ filters ([#2237](https://github.com/supabase/supabase-py/issues/2237)) ([fb096a4](https://github.com/supabase/supabase-py/commit/fb096a48b4c2f1ead3dcb5c98da238ae240ed60b))
* **postgrest:** quote in_ values with whitespace at either end ([#2247](https://github.com/supabase/supabase-py/issues/2247)) ([5469d54](https://github.com/supabase/supabase-py/commit/5469d54e0c9846ba2de2dd7eba4d684e207bd68e))
* **postgrest:** send a read-only rpc with a list or dict argument as post ([#2238](https://github.com/supabase/supabase-py/issues/2238)) ([8e10f65](https://github.com/supabase/supabase-py/commit/8e10f65081e3bcb4fcf47515d88c6394d805fa98))
* **realtime:** give every consumer of channel.messages() its own queue ([#2241](https://github.com/supabase/supabase-py/issues/2241)) ([b6d1e3a](https://github.com/supabase/supabase-py/commit/b6d1e3ae975fc71d69e6f6256ec0e95a55f185a3))
* **storage:** drop iceberg capabilities removed from the registry ([#2230](https://github.com/supabase/supabase-py/issues/2230)) ([50313c3](https://github.com/supabase/supabase-py/commit/50313c3d94802983bf6272537e5bb044a1eb746d))
* **utils:** do not follow redirects to another origin ([#2243](https://github.com/supabase/supabase-py/issues/2243)) ([45c1c97](https://github.com/supabase/supabase-py/commit/45c1c97ae95097f0866ee2b4cea8cea27b9c718d))


### Documentation

* restrict v2 contributions to security and severe bug fixes ([#2245](https://github.com/supabase/supabase-py/issues/2245)) ([bde69e3](https://github.com/supabase/supabase-py/commit/bde69e31b10bf75268d3aa335fde96877f78f87b))

## [3.0.0-a3](https://github.com/supabase/supabase-py/compare/v3.0.0-a2...v3.0.0-a3) (2026-12-10)


### ⚠ BREAKING CHANGES

* **postgrest:** align the string builder with the typed api ([#2208](https://github.com/supabase/supabase-py/issues/2208))
* **auth:** take keyword arguments in the sign-in methods ([#2206](https://github.com/supabase/supabase-py/issues/2206))
* name every error class *Error with one casing ([#2203](https://github.com/supabase/supabase-py/issues/2203))
* **supabase:** restore the stored session in create_client and create_async_client ([#2205](https://github.com/supabase/supabase-py/issues/2205))
* count storage retries like RetryPolicy and drop the http_send timeout ([#2207](https://github.com/supabase/supabase-py/issues/2207))
* one lifecycle for set_auth, closing and the HTTP status name ([#2202](https://github.com/supabase/supabase-py/issues/2202))
* raise errors within their documented base classes ([#2204](https://github.com/supabase/supabase-py/issues/2204))
* **storage:** align vector and analytics buckets with file buckets ([#2201](https://github.com/supabase/supabase-py/issues/2201))
* snake_case fields, datetime timestamps and open enums in response models ([#2200](https://github.com/supabase/supabase-py/issues/2200))
* **storage:** make upload and vector options keyword-only ([#2199](https://github.com/supabase/supabase-py/issues/2199))
* rename enum members to upper case ([#2197](https://github.com/supabase/supabase-py/issues/2197))
* export the types that public signatures use ([#2198](https://github.com/supabase/supabase-py/issues/2198))
* **realtime:** make messages a method and default private() to True ([#2193](https://github.com/supabase/supabase-py/issues/2193))

### Features

* **auth:** add mfa recovery codes ([#2221](https://github.com/supabase/supabase-py/issues/2221)) ([6df8bf9](https://github.com/supabase/supabase-py/commit/6df8bf98cd05c2af023db690f26a19d2cf80f248))
* **auth:** take keyword arguments in the sign-in methods ([#2206](https://github.com/supabase/supabase-py/issues/2206)) ([b750438](https://github.com/supabase/supabase-py/commit/b750438e7773755cbea7392a9479115537374d58))
* **auth:** verify ES384 and ES512 jwts locally in get_claims ([#2190](https://github.com/supabase/supabase-py/issues/2190)) ([4210c1a](https://github.com/supabase/supabase-py/commit/4210c1ad1f1d51caaeb84c908c4e0dab18c70576))
* export the types that public signatures use ([#2198](https://github.com/supabase/supabase-py/issues/2198)) ([69db287](https://github.com/supabase/supabase-py/commit/69db287c37ebe491c276b72621b20cfd43b30ac5))
* name every error class *Error with one casing ([#2203](https://github.com/supabase/supabase-py/issues/2203)) ([96077bd](https://github.com/supabase/supabase-py/commit/96077bd9025d9d791eb6b81158e77776afca2d0d))
* one lifecycle for set_auth, closing and the HTTP status name ([#2202](https://github.com/supabase/supabase-py/issues/2202)) ([b81da75](https://github.com/supabase/supabase-py/commit/b81da751b27b5e132db8a8d7723c9a91eb9e8742))
* **postgrest:** align the string builder with the typed api ([#2208](https://github.com/supabase/supabase-py/issues/2208)) ([fc0ff2c](https://github.com/supabase/supabase-py/commit/fc0ff2ca4931705d4d0f244f3f7d47fbd2730808))
* snake_case fields, datetime timestamps and open enums in response models ([#2200](https://github.com/supabase/supabase-py/issues/2200)) ([c253bae](https://github.com/supabase/supabase-py/commit/c253bae3e81e0a635ddfab67991d30e2a1fe2ef7))
* **storage:** align vector and analytics buckets with file buckets ([#2201](https://github.com/supabase/supabase-py/issues/2201)) ([a346dcf](https://github.com/supabase/supabase-py/commit/a346dcf7939f346f8ebec574ffd668036d901413))
* **supabase:** add access_token for third-party auth ([#2216](https://github.com/supabase/supabase-py/issues/2216)) ([4c72b80](https://github.com/supabase/supabase-py/commit/4c72b80dbd7ed30220224bb3feea1465652f30e0))
* **supabase:** originate a trace context when no trace is active ([#2218](https://github.com/supabase/supabase-py/issues/2218)) ([41a1894](https://github.com/supabase/supabase-py/commit/41a1894dedc223c8c97b924834b23c09b0c16c1d))
* **supabase:** propagate the active opentelemetry trace context ([#2219](https://github.com/supabase/supabase-py/issues/2219)) ([cc5b662](https://github.com/supabase/supabase-py/commit/cc5b66232bea78d242936341cdca7114cffad279))


### Bug Fixes

* **auth:** match list_clients and link_identity entries in sdk-compliance.yaml ([#2195](https://github.com/supabase/supabase-py/issues/2195)) ([14a85dd](https://github.com/supabase/supabase-py/commit/14a85ddc3c748810c1c35c0571366c5adabad73d))
* count storage retries like RetryPolicy and drop the http_send timeout ([#2207](https://github.com/supabase/supabase-py/issues/2207)) ([e6b706d](https://github.com/supabase/supabase-py/commit/e6b706d65b7f4fedb9a97b3130b5b3d8ee587e38))
* **functions:** only accept json values in a mapping or sequence invoke body ([#2191](https://github.com/supabase/supabase-py/issues/2191)) ([02193d9](https://github.com/supabase/supabase-py/commit/02193d9c3e30303ce393f95bac1fbf956917b333))
* raise errors within their documented base classes ([#2204](https://github.com/supabase/supabase-py/issues/2204)) ([a936110](https://github.com/supabase/supabase-py/commit/a93611027d5b4280af10bf87fde32ed03b271447))
* **realtime:** rejoin a channel after a server phx_error ([#2212](https://github.com/supabase/supabase-py/issues/2212)) ([5720fd2](https://github.com/supabase/supabase-py/commit/5720fd21982d54258d38beb53a6958e951e9ab86))
* **storage:** list vector buckets without sending null options ([#2225](https://github.com/supabase/supabase-py/issues/2225)) ([9f76566](https://github.com/supabase/supabase-py/commit/9f765665c6a08ed1d9c2937b04ee34ad35a5e16d))
* **storage:** make upload and vector options keyword-only ([#2199](https://github.com/supabase/supabase-py/issues/2199)) ([5a72704](https://github.com/supabase/supabase-py/commit/5a7270483f958a91a2cad6bedda2ff267a9b3c5f))
* **supabase:** restore the stored session in create_client and create_async_client ([#2205](https://github.com/supabase/supabase-py/issues/2205)) ([c5ed0d1](https://github.com/supabase/supabase-py/commit/c5ed0d1323bbb730e2aa8848820cf46b3f4b6874))
* **utils:** give errors the trace id that was sent on the wire ([#2220](https://github.com/supabase/supabase-py/issues/2220)) ([0d3466a](https://github.com/supabase/supabase-py/commit/0d3466aaed72874bebe8ccd2582d2c40ee0d256d))


### Code Refactoring

* **realtime:** make messages a method and default private() to True ([#2193](https://github.com/supabase/supabase-py/issues/2193)) ([741c692](https://github.com/supabase/supabase-py/commit/741c69272af7fd44d719f921403b9e79e3900e67))
* rename enum members to upper case ([#2197](https://github.com/supabase/supabase-py/issues/2197)) ([359b6f1](https://github.com/supabase/supabase-py/commit/359b6f10470123c8f113ffeb628c2fcac9d15243))

## [3.0.0-a2](https://github.com/supabase/supabase-py/compare/v3.0.0-a1...v3.0.0-a2) (2026-12-03)


### ⚠ BREAKING CHANGES

* **postgrest:** make type errors name bad rows, bad filter values and a missing where() ([#2176](https://github.com/supabase/supabase-py/issues/2176))
* **auth:** type the uuid ids of auth as uuid.UUID ([#2174](https://github.com/supabase/supabase-py/issues/2174))
* retry the database and storage by their fixed specs ([#2148](https://github.com/supabase/supabase-py/issues/2148))
* **realtime:** rejoin channels on the next connect after aclose() ([#2135](https://github.com/supabase/supabase-py/issues/2135))
* **postgrest:** make the table class the table ([#2151](https://github.com/supabase/supabase-py/issues/2151))
* log requests through a supabase logger hierarchy without secrets ([#2109](https://github.com/supabase/supabase-py/issues/2109))
* **realtime:** add http_send and raise from send_broadcast on an unjoined channel ([#2110](https://github.com/supabase/supabase-py/issues/2110))
* **storage:** stream uploads and downloads ([#2105](https://github.com/supabase/supabase-py/issues/2105))
* **storage:** add copy and move options and return the object id from upload ([#2104](https://github.com/supabase/supabase-py/issues/2104))
* **auth:** return pagination info and lazy iterators from admin list_users ([#2102](https://github.com/supabase/supabase-py/issues/2102))
* **supabase:** reject a supabase_url that does not use https ([#2098](https://github.com/supabase/supabase-py/issues/2098))
* **realtime:** reject ws urls on hosts that are not loopback ([#2092](https://github.com/supabase/supabase-py/issues/2092))
* **realtime:** align presence with the presence specs ([#2088](https://github.com/supabase/supabase-py/issues/2088))
* **realtime:** rejoin channels after a reconnect and time out pushes ([#2082](https://github.com/supabase/supabase-py/issues/2082))
* **storage:** drop the legacy list endpoint and make list-v2 the only list ([#2067](https://github.com/supabase/supabase-py/issues/2067))
* **realtime:** flatten the postgres_changes payload ([#2055](https://github.com/supabase/supabase-py/issues/2055))
* **postgrest:** return csv() results as a TextAPIResponse ([#2051](https://github.com/supabase/supabase-py/issues/2051))
* **postgrest:** parse responses with json.loads and return scalar RPC results ([#2049](https://github.com/supabase/supabase-py/issues/2049))
* **postgrest:** send datetime filter values as iso 8601 with an offset ([#2047](https://github.com/supabase/supabase-py/issues/2047))
* **supabase:** share one lazily connecting realtime client per AsyncClient ([#2034](https://github.com/supabase/supabase-py/issues/2034))
* **realtime:** rename RealtimeClient.close() to aclose() ([#2036](https://github.com/supabase/supabase-py/issues/2036))
* **realtime:** move to protocol 2.0.0 with binary broadcast ([#2033](https://github.com/supabase/supabase-py/issues/2033))
* add a shared retry policy with Retry-After, jitter and per-client configuration ([#2030](https://github.com/supabase/supabase-py/issues/2030))
* **postgrest:** type text_search options and the response shape ([#2028](https://github.com/supabase/supabase-py/issues/2028))
* **postgrest:** require a filter or all() on update() and delete() ([#2025](https://github.com/supabase/supabase-py/issues/2025))
* **postgrest:** make the request builders immutable ([#2023](https://github.com/supabase/supabase-py/issues/2023))
* **auth:** typed auth state changes and a single-flight session refresh core ([#2021](https://github.com/supabase/supabase-py/issues/2021))
* add a root SupabaseError and wrap transport errors in every package ([#2018](https://github.com/supabase/supabase-py/issues/2018))
* **functions:** remove FunctionsError.to_dict and FunctionsApiErrorDict ([#2015](https://github.com/supabase/supabase-py/issues/2015))
* **supabase:** replace ClientOptions with keyword arguments and per-service options ([#2011](https://github.com/supabase/supabase-py/issues/2011))
* add configurable request timeouts for every service ([#2010](https://github.com/supabase/supabase-py/issues/2010))
* **realtime:** raise send failures instead of writing to a failed connection ([#2007](https://github.com/supabase/supabase-py/issues/2007))
* **realtime:** honor heartbeat intervals below 15 seconds and accept float durations ([#2006](https://github.com/supabase/supabase-py/issues/2006))
* raise the minimum python version to 3.12 ([#2002](https://github.com/supabase/supabase-py/issues/2002))
* **supabase:** freeze the option and parameter dataclasses ([#2000](https://github.com/supabase/supabase-py/issues/2000))
* **supabase:** share one client implementation between AsyncClient and Client ([#1998](https://github.com/supabase/supabase-py/issues/1998))
* **storage:** take upsert as a bool in upload and create_signed_upload_url ([#1997](https://github.com/supabase/supabase-py/issues/1997))
* **storage:** treat object keys as literal strings ([#1987](https://github.com/supabase/supabase-py/issues/1987))
* spell out abbreviations in public names ([#1981](https://github.com/supabase/supabase-py/issues/1981))
* **functions,postgrest:** stop importing httpx outside the httpx adapter ([#1977](https://github.com/supabase/supabase-py/issues/1977))

### Features

* add a root SupabaseError and wrap transport errors in every package ([#2018](https://github.com/supabase/supabase-py/issues/2018)) ([ac8950f](https://github.com/supabase/supabase-py/commit/ac8950f614ba714211bfb62c15656332c90a7e57))
* add a shared retry policy with Retry-After, jitter and per-client configuration ([#2030](https://github.com/supabase/supabase-py/issues/2030)) ([885bfc5](https://github.com/supabase/supabase-py/commit/885bfc5da6a8e809873ba1e68443178adb652547))
* add configurable request timeouts for every service ([#2010](https://github.com/supabase/supabase-py/issues/2010)) ([50354b6](https://github.com/supabase/supabase-py/commit/50354b63c65d8e395f7de3c18e61eb90779dad8d))
* **auth:** add admin custom OIDC and OAuth providers and the custom: prefix ([#2131](https://github.com/supabase/supabase-py/issues/2131)) ([c02c43b](https://github.com/supabase/supabase-py/commit/c02c43b5a96ab21e75b2db5a78d75f53a262c10c))
* **auth:** add admin mfa update_factor ([#2129](https://github.com/supabase/supabase-py/issues/2129)) ([75b9e1d](https://github.com/supabase/supabase-py/commit/75b9e1df5c099aa5db969c5a7617b26dff0fe92e))
* **auth:** add admin sign_out ([#2108](https://github.com/supabase/supabase-py/issues/2108)) ([0df6509](https://github.com/supabase/supabase-py/commit/0df65095ba303330adc11ff3e8c2a1df7ae554c1))
* **auth:** add admin SSO provider management ([#2132](https://github.com/supabase/supabase-py/issues/2132)) ([8382fef](https://github.com/supabase/supabase-py/commit/8382fefb59d61943f1a1f144dd4497160f2cbe86))
* **auth:** add the oauth server consent apis ([#2167](https://github.com/supabase/supabase-py/issues/2167)) ([20579fa](https://github.com/supabase/supabase-py/commit/20579fa3af5a94b825ddd6d2dca1b9c474199081))
* **auth:** detect pkce codes and error redirects in initialize_from_url ([#2124](https://github.com/supabase/supabase-py/issues/2124)) ([8032d97](https://github.com/supabase/supabase-py/commit/8032d9754fabecd21417c8d0d4e4836dee1beed1))
* **auth:** return pagination info and lazy iterators from admin list_users ([#2102](https://github.com/supabase/supabase-py/issues/2102)) ([7388531](https://github.com/supabase/supabase-py/commit/73885310f17645273d303b790021c2504ff31c10))
* **auth:** type the uuid ids of auth as uuid.UUID ([#2174](https://github.com/supabase/supabase-py/issues/2174)) ([374e628](https://github.com/supabase/supabase-py/commit/374e628aed0a3db516d62d7eddd111694c3a44c1))
* **auth:** typed auth state changes and a single-flight session refresh core ([#2021](https://github.com/supabase/supabase-py/issues/2021)) ([1f56185](https://github.com/supabase/supabase-py/commit/1f56185a062d75ec2c31694eeb8633705a76f0bc))
* **functions:** add response json() and accept dates and uuids in the invoke body ([#2182](https://github.com/supabase/supabase-py/issues/2182)) ([d95b55e](https://github.com/supabase/supabase-py/commit/d95b55ecb594f4128a6c6d4f545064b3714cb54c))
* **functions:** stream invocation responses and parse server-sent events ([#2111](https://github.com/supabase/supabase-py/issues/2111)) ([0af8711](https://github.com/supabase/supabase-py/commit/0af87115738a2366e9a12547ce42dfdff337ae71))
* log requests through a supabase logger hierarchy without secrets ([#2109](https://github.com/supabase/supabase-py/issues/2109)) ([76d87d4](https://github.com/supabase/supabase-py/commit/76d87d4eb4c76d544ffc19a0bbe7a7ae04d7836d))
* **postgrest:** add casts, JSON paths and aggregates as column expressions ([#2114](https://github.com/supabase/supabase-py/issues/2114)) ([b3d4810](https://github.com/supabase/supabase-py/commit/b3d4810ddf3e0fb0d72583bf5d171e8f232307ec))
* **postgrest:** add column expressions and the filter tree ([#2041](https://github.com/supabase/supabase-py/issues/2041)) ([82e2bb3](https://github.com/supabase/supabase-py/commit/82e2bb336029667875e3439d08f774624f347aa3))
* **postgrest:** add embedded relations and scopes ([#2117](https://github.com/supabase/supabase-py/issues/2117)) ([9dfc8ac](https://github.com/supabase/supabase-py/commit/9dfc8ac9efbd2ffc541598471c5845b3bc7c9975))
* **postgrest:** add is_distinct, dry_run and geojson to the string builder ([#2113](https://github.com/supabase/supabase-py/issues/2113)) ([b922058](https://github.com/supabase/supabase-py/commit/b922058c3402cdee9124a5730e371f9666774ec5))
* **postgrest:** add projection models with select_as ([#2122](https://github.com/supabase/supabase-py/issues/2122)) ([9779632](https://github.com/supabase/supabase-py/commit/97796321e6ad2c59369ecff24c74cf78b66d1344))
* **postgrest:** add scalars() for single-column selects ([#2158](https://github.com/supabase/supabase-py/issues/2158)) ([b8f5f7c](https://github.com/supabase/supabase-py/commit/b8f5f7cc37f380ece061883d3d01d4926ca70fbe))
* **postgrest:** add the remaining filter operators and orderings ([#2042](https://github.com/supabase/supabase-py/issues/2042)) ([d1e755d](https://github.com/supabase/supabase-py/commit/d1e755de69fda17a4095ffa9063179113c4bd10f))
* **postgrest:** add the table definition, the request value and the executor ([#2043](https://github.com/supabase/supabase-py/issues/2043)) ([1217f42](https://github.com/supabase/supabase-py/commit/1217f4225daf359216ceaf6662719a7cd258a227))
* **postgrest:** add the typed query builder ([#2044](https://github.com/supabase/supabase-py/issues/2044)) ([e0ee463](https://github.com/supabase/supabase-py/commit/e0ee463cda269ca63fdae3d284fda4019bc9bd4e))
* **postgrest:** add typed rpc ([#2120](https://github.com/supabase/supabase-py/issues/2120)) ([a709bbc](https://github.com/supabase/supabase-py/commit/a709bbcf386fa031a3e8176d9f3e9b453c441f54))
* **postgrest:** make the table class the table ([#2151](https://github.com/supabase/supabase-py/issues/2151)) ([945feea](https://github.com/supabase/supabase-py/commit/945feea6739ab96fbd4baf3934b2d7e3920bedc3))
* **postgrest:** require a filter or all() on update() and delete() ([#2025](https://github.com/supabase/supabase-py/issues/2025)) ([29843bd](https://github.com/supabase/supabase-py/commit/29843bdca5e2e97ce50be2648d716975c2cb927e))
* **postgrest:** statement-style query entry points ([#2153](https://github.com/supabase/supabase-py/issues/2153)) ([5fe86db](https://github.com/supabase/supabase-py/commit/5fe86db8cf2b202dd1ff51405a2aabf930942508))
* **postgrest:** type text_search options and the response shape ([#2028](https://github.com/supabase/supabase-py/issues/2028)) ([d3dd14b](https://github.com/supabase/supabase-py/commit/d3dd14bdae69550b5c81f25d216ae7acc4b9f199))
* **realtime:** accept typed tables, filters and columns in postgres_changes ([#2126](https://github.com/supabase/supabase-py/issues/2126)) ([854038e](https://github.com/supabase/supabase-py/commit/854038efc31773dda0dd8cf89ad70ddb46a828e7))
* **realtime:** add a custom websocket transport and deferred disconnect ([#2115](https://github.com/supabase/supabase-py/issues/2115)) ([7554c3e](https://github.com/supabase/supabase-py/commit/7554c3e178e09f464764e8e7fa996a37b5f8eacf))
* **realtime:** add http_send and raise from send_broadcast on an unjoined channel ([#2110](https://github.com/supabase/supabase-py/issues/2110)) ([575f4c6](https://github.com/supabase/supabase-py/commit/575f4c60ca9456eed6839ddcaf4d7785a08b3d8a))
* **realtime:** add the persist option to send_broadcast and http_send ([#2118](https://github.com/supabase/supabase-py/issues/2118)) ([1fb7ad7](https://github.com/supabase/supabase-py/commit/1fb7ad7b395fadb42b8f4cbf071d4d2e8821b4d2))
* **realtime:** decode typed postgres changes into the generated row types ([#2185](https://github.com/supabase/supabase-py/issues/2185)) ([57417e0](https://github.com/supabase/supabase-py/commit/57417e068dd272dfc60d1e759b7929591d6c6667))
* **realtime:** expose connection state and heartbeat statuses ([#2087](https://github.com/supabase/supabase-py/issues/2087)) ([7751295](https://github.com/supabase/supabase-py/commit/7751295f6ed93918022488c1b393a23a8902edb9))
* **realtime:** flatten the postgres_changes payload ([#2055](https://github.com/supabase/supabase-py/issues/2055)) ([569e6fa](https://github.com/supabase/supabase-py/commit/569e6fa4363a5cd525ac5d143beefe400b2711d5))
* **realtime:** move to protocol 2.0.0 with binary broadcast ([#2033](https://github.com/supabase/supabase-py/issues/2033)) ([92d524c](https://github.com/supabase/supabase-py/commit/92d524c1d8778d0dc0070663c28413b308722561))
* **realtime:** rename RealtimeClient.close() to aclose() ([#2036](https://github.com/supabase/supabase-py/issues/2036)) ([6eca35f](https://github.com/supabase/supabase-py/commit/6eca35f9efd3afb6049919edcaa657de135b82ec))
* **realtime:** wait for the server to confirm postgres changes before joining ([#2183](https://github.com/supabase/supabase-py/issues/2183)) ([ac6236f](https://github.com/supabase/supabase-py/commit/ac6236f921aaaf7c4037e11f006a9c5be89c4086))
* **storage:** add bucket lifecycle policies ([#2130](https://github.com/supabase/supabase-py/issues/2130)) ([ff8a232](https://github.com/supabase/supabase-py/commit/ff8a2321b95bf7a6d45d0c8e354b283692f36eaf))
* **storage:** add cache_nonce to signed, public and download URLs ([#2123](https://github.com/supabase/supabase-py/issues/2123)) ([cfa5f89](https://github.com/supabase/supabase-py/commit/cfa5f895c7714aae00c7a804007754af459e38a5))
* **storage:** add copy and move options and return the object id from upload ([#2104](https://github.com/supabase/supabase-py/issues/2104)) ([a0797de](https://github.com/supabase/supabase-py/commit/a0797de1dbf81f73cd57b29e388690fde63be88b))
* **storage:** add file versioning ([#2133](https://github.com/supabase/supabase-py/issues/2133)) ([d1d4a31](https://github.com/supabase/supabase-py/commit/d1d4a31713c6f220d90e3652a65a9bbb07d1f4d0))
* **storage:** add resumable uploads with pause, resume and cancel ([#2125](https://github.com/supabase/supabase-py/issues/2125)) ([3ad73d9](https://github.com/supabase/supabase-py/commit/3ad73d913770316b6973238e576531a4c37c3643))
* **storage:** download byte ranges and resume partial downloads ([#2119](https://github.com/supabase/supabase-py/issues/2119)) ([9de9bd9](https://github.com/supabase/supabase-py/commit/9de9bd9aaf7db36d51a5dc1ba913ec5d50f41adf))
* **storage:** paginate list lazily and add list_buckets options ([#2103](https://github.com/supabase/supabase-py/issues/2103)) ([1535ff7](https://github.com/supabase/supabase-py/commit/1535ff755592034654c49707127e1033ba21de69))
* **storage:** purge the cdn cache for a file, a bucket or the project ([#2164](https://github.com/supabase/supabase-py/issues/2164)) ([7665cb7](https://github.com/supabase/supabase-py/commit/7665cb7078eec6f8ccb8e65a5c611931ea7becc4))
* **storage:** report upload and download progress ([#2116](https://github.com/supabase/supabase-py/issues/2116)) ([ee7b1d4](https://github.com/supabase/supabase-py/commit/ee7b1d407fa24b7c0e69761194d15db0b4edf094))
* **storage:** stream uploads and downloads ([#2105](https://github.com/supabase/supabase-py/issues/2105)) ([9c39732](https://github.com/supabase/supabase-py/commit/9c39732c1670b8d11ea24c52dfe59c14b2b86ddf))
* **supabase:** add close() and aclose() to the top-level client ([#2035](https://github.com/supabase/supabase-py/issues/2035)) ([1ab137d](https://github.com/supabase/supabase-py/commit/1ab137d884f2ab2bc55b2065877be1a763ea97e0))
* **supabase:** add with_token() for per-request clients ([#2032](https://github.com/supabase/supabase-py/issues/2032)) ([236b2a1](https://github.com/supabase/supabase-py/commit/236b2a16e4f8bb25a4a80c18311b6200d1bafdf2))
* **supabase:** expose the typed API on the client ([#2121](https://github.com/supabase/supabase-py/issues/2121)) ([04663b9](https://github.com/supabase/supabase-py/commit/04663b9552606aa767da2ad66d9c4a43655462ec))
* **supabase:** pull the realtime access token from the auth session ([#2038](https://github.com/supabase/supabase-py/issues/2038)) ([73a65b4](https://github.com/supabase/supabase-py/commit/73a65b48b96b779461954ccfaae09dbd489304d8)), closes [#1210](https://github.com/supabase/supabase-py/issues/1210)
* **supabase:** replace ClientOptions with keyword arguments and per-service options ([#2011](https://github.com/supabase/supabase-py/issues/2011)) ([797f938](https://github.com/supabase/supabase-py/commit/797f938f87a9fbbe8f9ef009f046293026ede641))
* **typegen:** enums from check constraints and typed jsonb from pg_jsonschema ([#2186](https://github.com/supabase/supabase-py/issues/2186)) ([335e9f2](https://github.com/supabase/supabase-py/commit/335e9f2157bfc69b6c16c7b331e5d2638908bdc8))
* **typegen:** generate the typed API from a Python generator ([#2128](https://github.com/supabase/supabase-py/issues/2128)) ([21343e1](https://github.com/supabase/supabase-py/commit/21343e12b579c7e69be276bd484651d0cdf107f1))
* **typegen:** let generated write types set a column to the server time ([#2168](https://github.com/supabase/supabase-py/issues/2168)) ([c5083dd](https://github.com/supabase/supabase-py/commit/c5083ddc3718c3f7b23b97227a1c5e1c4b49a863))


### Bug Fixes

* **auth:** align get_claims with the spec ([#2081](https://github.com/supabase/supabase-py/issues/2081)) ([7320cd2](https://github.com/supabase/supabase-py/commit/7320cd232d70386fe6a921068e2c60aef9d0fc09))
* **auth:** align sign_out with the sign-out spec ([#2080](https://github.com/supabase/supabase-py/issues/2080)) ([101277a](https://github.com/supabase/supabase-py/commit/101277a4ee724468b2b04c6821b32edb162fdc75))
* **auth:** count session expiry from local receipt time ([#2146](https://github.com/supabase/supabase-py/issues/2146)) ([89d39bc](https://github.com/supabase/supabase-py/commit/89d39bc994a2b63721336fdbf98754b759f3eb90))
* **auth:** keep a refresh that completes during update_user ([#2147](https://github.com/supabase/supabase-py/issues/2147)) ([25ca3e9](https://github.com/supabase/supabase-py/commit/25ca3e98b95c000c36721a51b29e484bfd6e0ffe))
* **auth:** make the sync test generator reproduce the committed sync tests ([#1971](https://github.com/supabase/supabase-py/issues/1971)) ([5523e0b](https://github.com/supabase/supabase-py/commit/5523e0b141bf7f3a207211c7c6e68312aa2ace8b))
* **auth:** notify password recovery from verify_otp and pkce exchanges ([#2057](https://github.com/supabase/supabase-py/issues/2057)) ([e05176b](https://github.com/supabase/supabase-py/commit/e05176b152ea9ddc1ce5f5a78dae7afa165729d8))
* **auth:** port the v2 response parsing fixes ([#2058](https://github.com/supabase/supabase-py/issues/2058)) ([16825e8](https://github.com/supabase/supabase-py/commit/16825e8d46654084f2ad3a83fa0f4e02c8850f2e))
* **auth:** raise AuthInvalidJwtError for malformed JWTs in decode_jwt ([#2056](https://github.com/supabase/supabase-py/issues/2056)) ([868f681](https://github.com/supabase/supabase-py/commit/868f681bb9d78f6cc40f3e3fc495ca8d846c94ce))
* **auth:** raise AuthInvalidJwtError for non-JWT access tokens in set_session ([#2059](https://github.com/supabase/supabase-py/issues/2059)) ([27dcc04](https://github.com/supabase/supabase-py/commit/27dcc0454e7de5b54bfe3e37ef655114c187ec2c))
* **auth:** raise the API error when fetching the JWKS fails ([#2079](https://github.com/supabase/supabase-py/issues/2079)) ([a5e9e1a](https://github.com/supabase/supabase-py/commit/a5e9e1a97468ba33da26d194d8e5a7aaf60f2543))
* **auth:** read implicit grant params from the url fragment ([#2060](https://github.com/supabase/supabase-py/issues/2060)) ([9fac82d](https://github.com/supabase/supabase-py/commit/9fac82daa9af73a48baa08a65474f22210240e3f))
* **auth:** reject implicit flow tokens on a pkce client ([#2145](https://github.com/supabase/supabase-py/issues/2145)) ([f106751](https://github.com/supabase/supabase-py/commit/f10675172a4fcc48dc3eef9806d41990f0fd98c9))
* **auth:** start refresh token retry backoff at 200 milliseconds ([#1978](https://github.com/supabase/supabase-py/issues/1978)) ([394a690](https://github.com/supabase/supabase-py/commit/394a69020f8135746f78931178ba06a258cd715e))
* **deps:** raise the pyjwt floor to 2.15.1 and install pyiceberg with pyarrow ([#1993](https://github.com/supabase/supabase-py/issues/1993)) ([14e4d9a](https://github.com/supabase/supabase-py/commit/14e4d9a1501e96a95501c207b36bdb0573cd3e63))
* **functions,postgrest:** stop importing httpx outside the httpx adapter ([#1977](https://github.com/supabase/supabase-py/issues/1977)) ([5331957](https://github.com/supabase/supabase-py/commit/533195702a4e61bca4f19aae9680d7b13d85437d))
* **functions:** accept regions that are not in FunctionRegion ([#2091](https://github.com/supabase/supabase-py/issues/2091)) ([4a311ef](https://github.com/supabase/supabase-py/commit/4a311ef6095796dc99010bc6355f6aa1130480f8))
* **functions:** keep the query string when invoking a function ([#2064](https://github.com/supabase/supabase-py/issues/2064)) ([d49f13b](https://github.com/supabase/supabase-py/commit/d49f13b057ef18e1899d95088ed99a7c10272ffe))
* **postgrest:** accept generated TypedDict types in insert, upsert and update ([#2062](https://github.com/supabase/supabase-py/issues/2062)) ([439735e](https://github.com/supabase/supabase-py/commit/439735e045eba8a6332d2c031c280425f7d0170a))
* **postgrest:** count maybe_single rows like the server does ([#2157](https://github.com/supabase/supabase-py/issues/2157)) ([5c653fb](https://github.com/supabase/supabase-py/commit/5c653fb00046d7c3c53db6ab72a37f84ed11d4c8))
* **postgrest:** describe bodiless and non-JSON error responses with the status phrase, Proxy-Status code and decoded body ([#2061](https://github.com/supabase/supabase-py/issues/2061)) ([90d19c9](https://github.com/supabase/supabase-py/commit/90d19c98b074d213672edcea1ecd783b79eb22e4))
* **postgrest:** describe non-PostgREST JSON error bodies by their status ([#2063](https://github.com/supabase/supabase-py/issues/2063)) ([7d0ff4a](https://github.com/supabase/supabase-py/commit/7d0ff4aab914af3d9eda610af91ec629222e2967))
* **postgrest:** escape bulk column names and reject None in in_() ([#2046](https://github.com/supabase/supabase-py/issues/2046)) ([cde16dc](https://github.com/supabase/supabase-py/commit/cde16dcfbbe6341bf35e4064b1e657e96cb92857))
* **postgrest:** keep bulk insert columns in first-seen order ([#2045](https://github.com/supabase/supabase-py/issues/2045)) ([efe7cf8](https://github.com/supabase/supabase-py/commit/efe7cf86fb07c968514e08d7eeef17386e8c0138))
* **postgrest:** make the request builders immutable ([#2023](https://github.com/supabase/supabase-py/issues/2023)) ([eb983ef](https://github.com/supabase/supabase-py/commit/eb983ef5ec72e4027c1c19eccac3a0f02c79986d)), closes [#1208](https://github.com/supabase/supabase-py/issues/1208)
* **postgrest:** make type errors name bad rows, bad filter values and a missing where() ([#2176](https://github.com/supabase/supabase-py/issues/2176)) ([d2d6992](https://github.com/supabase/supabase-py/commit/d2d6992d1a6bb798ed6d98bf292542c70986e7ed))
* **postgrest:** omit the columns parameter when a bulk insert has no keys ([#2048](https://github.com/supabase/supabase-py/issues/2048)) ([f80e732](https://github.com/supabase/supabase-py/commit/f80e7325db9e4da1a3d5cfc9dee1a2a4971f02a1))
* **postgrest:** parse responses with json.loads and return scalar RPC results ([#2049](https://github.com/supabase/supabase-py/issues/2049)) ([d5ead1f](https://github.com/supabase/supabase-py/commit/d5ead1f5618a7dcc2ab945ad14f300d6501c7e1e))
* **postgrest:** pass numeric test rows to values() as arguments ([#2179](https://github.com/supabase/supabase-py/issues/2179)) ([995ced5](https://github.com/supabase/supabase-py/commit/995ced549654fa5f3a309e5d3036518478f88f6e))
* **postgrest:** port small v2 request fixes ([#2050](https://github.com/supabase/supabase-py/issues/2050)) ([f13f7a3](https://github.com/supabase/supabase-py/commit/f13f7a3fdc4b65924408fd356eb85e5f40d698d4))
* **postgrest:** quote json path keys separately from the column name ([#2054](https://github.com/supabase/supabase-py/issues/2054)) ([f8f4dbf](https://github.com/supabase/supabase-py/commit/f8f4dbf313df7499e64cfb803902fce789b7bf02))
* **postgrest:** reject filters and transforms after insert() and upsert() ([#2022](https://github.com/supabase/supabase-py/issues/2022)) ([1166a75](https://github.com/supabase/supabase-py/commit/1166a759a40834284601644d6f339da8d507800d))
* **postgrest:** replace profile headers when switching schema ([#2075](https://github.com/supabase/supabase-py/issues/2075)) ([7572f13](https://github.com/supabase/supabase-py/commit/7572f1300ae738467cae75fba7d2b9be2d6a3f57))
* **postgrest:** return csv() results as a TextAPIResponse ([#2051](https://github.com/supabase/supabase-py/issues/2051)) ([fd9ff93](https://github.com/supabase/supabase-py/commit/fd9ff93616616ee5b87aee2893c58c15fc773076))
* **postgrest:** send datetime filter values as iso 8601 with an offset ([#2047](https://github.com/supabase/supabase-py/issues/2047)) ([8b1ab30](https://github.com/supabase/supabase-py/commit/8b1ab30a1d3720862fdb7fe75403f74ba0d42928))
* **postgrest:** type rpc() with count but no head as the filter builder ([#2053](https://github.com/supabase/supabase-py/issues/2053)) ([8323a9f](https://github.com/supabase/supabase-py/commit/8323a9f380ced9f8641ec62d05da154419950f22))
* **postgrest:** validate typed writes against the insert and update types and send aliased columns by name ([#2069](https://github.com/supabase/supabase-py/issues/2069)) ([9f44e88](https://github.com/supabase/supabase-py/commit/9f44e88c25347d624cea21fcf623a0346380f362))
* **realtime:** align presence with the presence specs ([#2088](https://github.com/supabase/supabase-py/issues/2088)) ([c6c65ab](https://github.com/supabase/supabase-py/commit/c6c65ab496bc91197b4098f1092c796285c2117d))
* **realtime:** fail pending pushes with ChannelClosedError when the connection drops ([#2159](https://github.com/supabase/supabase-py/issues/2159)) ([85aa344](https://github.com/supabase/supabase-py/commit/85aa344da40c022e9103e94d377e58dabffa5824))
* **realtime:** fail presence updates at once when the channel closes ([#2089](https://github.com/supabase/supabase-py/issues/2089)) ([5261272](https://github.com/supabase/supabase-py/commit/52612721c7ff029f4913dcbc7ee8e3c893611f80))
* **realtime:** honor heartbeat intervals below 15 seconds and accept float durations ([#2006](https://github.com/supabase/supabase-py/issues/2006)) ([c66e48e](https://github.com/supabase/supabase-py/commit/c66e48edb6c1d0ff02237472fd5468933755a760))
* **realtime:** move channels out of joined on phx_error, phx_close and dropped connections ([#2068](https://github.com/supabase/supabase-py/issues/2068)) ([2caaadf](https://github.com/supabase/supabase-py/commit/2caaadfcace92f9682f029e04ff11189a76c8f3a))
* **realtime:** port the v2 postgres_changes fixes ([#2052](https://github.com/supabase/supabase-py/issues/2052)) ([b672e62](https://github.com/supabase/supabase-py/commit/b672e62c169b858304778575e57f513ee755e9c1))
* **realtime:** raise send failures instead of writing to a failed connection ([#2007](https://github.com/supabase/supabase-py/issues/2007)) ([7f6add1](https://github.com/supabase/supabase-py/commit/7f6add13ebf4790fe225068986a85a4cf1fc4592))
* **realtime:** redact API keys and access tokens from debug logs ([#1992](https://github.com/supabase/supabase-py/issues/1992)) ([2b20207](https://github.com/supabase/supabase-py/commit/2b202075f15129283ae69bcfa64b42a2df0d72b7))
* **realtime:** reject ws urls on hosts that are not loopback ([#2092](https://github.com/supabase/supabase-py/issues/2092)) ([b16efdb](https://github.com/supabase/supabase-py/commit/b16efdbd273f0019e8d05d7b29e0168302597ecb))
* **realtime:** rejoin channels after a reconnect and time out pushes ([#2082](https://github.com/supabase/supabase-py/issues/2082)) ([56af8b0](https://github.com/supabase/supabase-py/commit/56af8b069020961fd222b26c950acaeb9e0d7bb3))
* **realtime:** rejoin channels on the next connect after aclose() ([#2135](https://github.com/supabase/supabase-py/issues/2135)) ([574864d](https://github.com/supabase/supabase-py/commit/574864d1999dccb3875e72795a08ee60679c0fc2))
* **realtime:** send the access token on every join and push it on every session change ([#2037](https://github.com/supabase/supabase-py/issues/2037)) ([20d29b6](https://github.com/supabase/supabase-py/commit/20d29b64547f4fbf503f19a9a557ff575cc9f3b3))
* retry the database and storage by their fixed specs ([#2148](https://github.com/supabase/supabase-py/issues/2148)) ([ad74bc0](https://github.com/supabase/supabase-py/commit/ad74bc004a19e1864239ae946b09212c1133a4eb))
* **storage:** drop the legacy list endpoint and make list-v2 the only list ([#2067](https://github.com/supabase/supabase-py/issues/2067)) ([cc2cc3b](https://github.com/supabase/supabase-py/commit/cc2cc3b33c04cc645670dcc1d3d4aab265c1fec7))
* **storage:** normalize object keys in every method and base exists() on object info ([#2097](https://github.com/supabase/supabase-py/issues/2097)) ([6e182b0](https://github.com/supabase/supabase-py/commit/6e182b0d8830ef4e34aed5c3c485320ee6e6bbfe))
* **storage:** port the v2 vector and analytics bucket fixes ([#2066](https://github.com/supabase/supabase-py/issues/2066)) ([4efbdbc](https://github.com/supabase/supabase-py/commit/4efbdbcdab8d5314f8cad9efcec1025cd8dbab6a))
* **storage:** raise valueerror when the analytics catalog has no api key ([#2093](https://github.com/supabase/supabase-py/issues/2093)) ([7321cab](https://github.com/supabase/supabase-py/commit/7321cabef548389aa89ed1375a57c833de48556f))
* **storage:** refuse iceberg calls storage does not serve ([#2142](https://github.com/supabase/supabase-py/issues/2142)) ([208a409](https://github.com/supabase/supabase-py/commit/208a409cb2261b61a331ac798bac95a719878496))
* **storage:** reject bucket ids that are not a single path segment ([#2154](https://github.com/supabase/supabase-py/issues/2154)) ([ab5ce6f](https://github.com/supabase/supabase-py/commit/ab5ce6feb20cb0a1e06747fc5f51bd997fd35cc7))
* **storage:** reject object keys with empty segments ([#2095](https://github.com/supabase/supabase-py/issues/2095)) ([2a49071](https://github.com/supabase/supabase-py/commit/2a49071dd6627a6c5c23bf026eb6065cc34219bc))
* **storage:** retry resumable uploads with a RetryPolicy of their own ([#2156](https://github.com/supabase/supabase-py/issues/2156)) ([8d47444](https://github.com/supabase/supabase-py/commit/8d47444f548d1c874490563e25987dbef168b456))
* **storage:** take upsert as a bool in upload and create_signed_upload_url ([#1997](https://github.com/supabase/supabase-py/issues/1997)) ([0331c57](https://github.com/supabase/supabase-py/commit/0331c57eff1569cd0ea69250a3bafc752b6d50e6)), closes [#1996](https://github.com/supabase/supabase-py/issues/1996)
* **storage:** treat object keys as literal strings ([#1987](https://github.com/supabase/supabase-py/issues/1987)) ([b54cba4](https://github.com/supabase/supabase-py/commit/b54cba4ff061cdcdd0b0d7cb1e38395aac1bf5ce))
* **supabase:** default to a 60 second request timeout with httpx and aiohttp ([#2096](https://github.com/supabase/supabase-py/issues/2096)) ([6a57d1f](https://github.com/supabase/supabase-py/commit/6a57d1f8d170f9b709c00b7111c434a569459b93))
* **supabase:** export create_client from supabase with httpx as the default backend ([#2083](https://github.com/supabase/supabase-py/issues/2083)) ([4200cb9](https://github.com/supabase/supabase-py/commit/4200cb941b5a2dc9c1a0d6e31389ce70a4349828))
* **supabase:** freeze the option and parameter dataclasses ([#2000](https://github.com/supabase/supabase-py/issues/2000)) ([7bcf067](https://github.com/supabase/supabase-py/commit/7bcf067c8a8d7f5bd65ba141392eb3d140b7314b))
* **supabase:** keep a secret key for data calls after a sign-in ([#2078](https://github.com/supabase/supabase-py/issues/2078)) ([336f27b](https://github.com/supabase/supabase-py/commit/336f27b4236a9ec414297a4b6a07b73b11fd8b94))
* **supabase:** keep the session token on every auth event that has one ([#1989](https://github.com/supabase/supabase-py/issues/1989)) ([0c07c58](https://github.com/supabase/supabase-py/commit/0c07c5860180dff7549154a38b899e5c0fc0e337))
* **supabase:** raise unexpected errors from the stored session lookup in create ([#2094](https://github.com/supabase/supabase-py/issues/2094)) ([7c658a7](https://github.com/supabase/supabase-py/commit/7c658a749c8c1223a2008e9f2fbdeded2ec3d9b1))
* **supabase:** reject a supabase_url that does not use https ([#2098](https://github.com/supabase/supabase-py/issues/2098)) ([91aa96e](https://github.com/supabase/supabase-py/commit/91aa96eb6b8e90548d4ebc534977fdfe4213cab4))
* **supabase:** reject non-string url and key in create_client ([#2065](https://github.com/supabase/supabase-py/issues/2065)) ([c49d791](https://github.com/supabase/supabase-py/commit/c49d791f193e2d3eeb97c8ab804eba82c9bd0d04))
* **supabase:** share one client implementation between AsyncClient and Client ([#1998](https://github.com/supabase/supabase-py/issues/1998)) ([76f31e2](https://github.com/supabase/supabase-py/commit/76f31e2431771024c09ff1b193a1fcedf4590ce9))
* **supabase:** share one lazily connecting realtime client per AsyncClient ([#2034](https://github.com/supabase/supabase-py/issues/2034)) ([60ce545](https://github.com/supabase/supabase-py/commit/60ce54577c80591fe007f83f6318e42f791f47a9))
* **supabase:** stop sending new-format api keys as bearer to edge functions ([#2005](https://github.com/supabase/supabase-py/issues/2005)) ([213ae34](https://github.com/supabase/supabase-py/commit/213ae34a1433ab4aa7f7fa7512ebf232c3bdbf90))
* **typegen:** emit tables as Table subclasses ([#2152](https://github.com/supabase/supabase-py/issues/2152)) ([f45233a](https://github.com/supabase/supabase-py/commit/f45233a4197e9141ff6d40e1ae681120287c7be6))
* **typegen:** import from supabase and pass ruff's type checking rules ([#2175](https://github.com/supabase/supabase-py/issues/2175)) ([26ef063](https://github.com/supabase/supabase-py/commit/26ef0631818c2ef2feebb260fbb1690ca08e5399))
* **typegen:** json schema nulls, integers and stable class names ([#2187](https://github.com/supabase/supabase-py/issues/2187)) ([1e044b6](https://github.com/supabase/supabase-py/commit/1e044b6362b2344858aa4aa0cc1f57a8f33e04be))
* **typegen:** read numeric as Decimal and text types as str ([#2177](https://github.com/supabase/supabase-py/issues/2177)) ([440d764](https://github.com/supabase/supabase-py/commit/440d76454f9c10531285d7558f6cc91da4e851fe))
* **typegen:** require the supabase release of its own version ([#2181](https://github.com/supabase/supabase-py/issues/2181)) ([7cdaf1a](https://github.com/supabase/supabase-py/commit/7cdaf1acc33e2c32fbac7887bb5a4b33ff2f0b56))
* **typegen:** write and pass json values as JSON ([#2180](https://github.com/supabase/supabase-py/issues/2180)) ([b43464e](https://github.com/supabase/supabase-py/commit/b43464e80780a9370911ee7b706579d07ee0728b))
* **utils:** drop credential headers on cross origin redirects ([#1994](https://github.com/supabase/supabase-py/issues/1994)) ([72bf760](https://github.com/supabase/supabase-py/commit/72bf76061090ce3ec539a6ec2f812f13ed7e9643))
* **utils:** keep name, docstring and signature of handle_http_io methods ([#1976](https://github.com/supabase/supabase-py/issues/1976)) ([68cb2b8](https://github.com/supabase/supabase-py/commit/68cb2b8d423eeea2fe8b731f24de9ce1e2345364))
* **utils:** keep the request's Authorization header over injected httpx client auth ([#1990](https://github.com/supabase/supabase-py/issues/1990)) ([8b6b049](https://github.com/supabase/supabase-py/commit/8b6b0490b173c687728d89f5388ab76e294f6e25))
* **utils:** type async request methods as coroutines and test cancelling them ([#2112](https://github.com/supabase/supabase-py/issues/2112)) ([e849e5e](https://github.com/supabase/supabase-py/commit/e849e5e78c542ad4122749625477709862810de3))


### Documentation

* add a taskboard example app on generated types ([#2171](https://github.com/supabase/supabase-py/issues/2171)) ([58fc417](https://github.com/supabase/supabase-py/commit/58fc4178b73fe54739b93d8f2a7eeac2c66ae2bc))
* **auth:** correct delete_factor claim that it signs the user out ([#2163](https://github.com/supabase/supabase-py/issues/2163)) ([a467f1b](https://github.com/supabase/supabase-py/commit/a467f1be6de5f9fff067329848822beb19f21157))
* clarify contribution policy for v3 and v2 ([#1958](https://github.com/supabase/supabase-py/issues/1958)) ([84b919e](https://github.com/supabase/supabase-py/commit/84b919e4c4e767bad1b3e682aca0b887b9dd2fa8))
* point agents to the SDK engineering principles ([#2127](https://github.com/supabase/supabase-py/issues/2127)) ([b8180cd](https://github.com/supabase/supabase-py/commit/b8180cdfd7e431142d78dc22a4dcadc07fa90d6d))
* restore support policy and service compatibility from v2 ([#1964](https://github.com/supabase/supabase-py/issues/1964)) ([05fa93e](https://github.com/supabase/supabase-py/commit/05fa93e44542d77997faeeeface85db617cc3e5f))
* simplify the READMEs and check Markdown format in CI ([#2160](https://github.com/supabase/supabase-py/issues/2160)) ([63799b1](https://github.com/supabase/supabase-py/commit/63799b16640aef4bf0969c65199af1c12c4c0205))
* update the READMEs to the v3 API and type-check their snippets in CI ([#2029](https://github.com/supabase/supabase-py/issues/2029)) ([9a5870d](https://github.com/supabase/supabase-py/commit/9a5870d81049c82fa7611a7ae1d31218969ca218))
* use Google style docstrings and check them in CI ([#2139](https://github.com/supabase/supabase-py/issues/2139)) ([9513be8](https://github.com/supabase/supabase-py/commit/9513be822e0735dfbb4f91cee456c160f9be57cf))
* **utils:** document request timeouts and redirects in the adapter guide ([#2017](https://github.com/supabase/supabase-py/issues/2017)) ([16b72eb](https://github.com/supabase/supabase-py/commit/16b72ebedf302536508743465bdcd80fe5a67f14))


### Miscellaneous Chores

* raise the minimum python version to 3.12 ([#2002](https://github.com/supabase/supabase-py/issues/2002)) ([1333baa](https://github.com/supabase/supabase-py/commit/1333baae19584b0d85a52a08e8b2c454b749c648))


### Code Refactoring

* **functions:** remove FunctionsError.to_dict and FunctionsApiErrorDict ([#2015](https://github.com/supabase/supabase-py/issues/2015)) ([4184f96](https://github.com/supabase/supabase-py/commit/4184f968543607b8c686f6fd3786d4d7e780f032))
* spell out abbreviations in public names ([#1981](https://github.com/supabase/supabase-py/issues/1981)) ([cdd399f](https://github.com/supabase/supabase-py/commit/cdd399fa4f8381da27e432fbbd59b8123b319a56))

## [2.31.0](https://github.com/supabase/supabase-py/compare/v2.30.1...v2.31.0) (2026-06-04)


### Features

* update X-Client-Info to use structured semicolon-delimited metadata ([#1479](https://github.com/supabase/supabase-py/issues/1479)) ([cb3857c](https://github.com/supabase/supabase-py/commit/cb3857cf54ff34de9842c447c349dfef7cd8c3c8))


### Bug Fixes

* **storage:** make pyiceberg an optional dependency ([#1513](https://github.com/supabase/supabase-py/issues/1513)) ([d16cfc0](https://github.com/supabase/supabase-py/commit/d16cfc090e6ca55f77b66a123250febc688cd75f))

## [2.30.1](https://github.com/supabase/supabase-py/compare/v2.30.0...v2.30.1) (2026-05-27)


### Documentation

* fix GitHub Issues link in CONTRIBUTING ([#1493](https://github.com/supabase/supabase-py/issues/1493)) ([01377f7](https://github.com/supabase/supabase-py/commit/01377f7f2fe13d7b990ab934cdc5c07bdab651a4))

## [2.30.0](https://github.com/supabase/supabase-py/compare/v2.29.0...v2.30.0) (2026-05-06)


### Features

* **auth:** add current_password to UserAttributes ([#1475](https://github.com/supabase/supabase-py/issues/1475)) ([13df40b](https://github.com/supabase/supabase-py/commit/13df40b9cafd332e56ca816a0406ac31e4a3fc4b))
* **postgrest:** allow select() chaining on write builders ([#1383](https://github.com/supabase/supabase-py/issues/1383)) ([3ed928c](https://github.com/supabase/supabase-py/commit/3ed928c84656872208b42b3462b03efbd491f0e5))
* **postgrest:** use model_construct to avoid validating twice ([#1484](https://github.com/supabase/supabase-py/issues/1484)) ([107bf4e](https://github.com/supabase/supabase-py/commit/107bf4e824bd731f13a252f37a7ae9518b56c8ff))

## [2.29.0](https://github.com/supabase/supabase-py/compare/v2.28.3...v2.29.0) (2026-04-22)


### Features

* **postgrest:** add retry logic on cloudflare errors ([#1449](https://github.com/supabase/supabase-py/issues/1449)) ([a282549](https://github.com/supabase/supabase-py/commit/a2825494a7ed20f35918ef0a02d5024d1a389fa2))


### Bug Fixes

* **storage:** make signedURL an optional string ([#1461](https://github.com/supabase/supabase-py/issues/1461)) ([611cdbb](https://github.com/supabase/supabase-py/commit/611cdbb6046601c973a106303146e4faa50b7756))

## [2.28.3](https://github.com/supabase/supabase-py/compare/v2.28.2...v2.28.3) (2026-03-20)


### Bug Fixes

* **postgrest:** fix maybe_single ([#1424](https://github.com/supabase/supabase-py/issues/1424)) ([c7f8f13](https://github.com/supabase/supabase-py/commit/c7f8f13b40c9f46a46276241f25c17f45b17e069))

## [2.28.2](https://github.com/supabase/supabase-py/compare/v2.28.1...v2.28.2) (2026-03-13)


### Bug Fixes

* **auth:** fix admin list factors payload format. ([#1415](https://github.com/supabase/supabase-py/issues/1415)) ([32843cf](https://github.com/supabase/supabase-py/commit/32843cf8346529e2b7fbcec9d0e787424b70e55c))

## [2.28.1](https://github.com/supabase/supabase-py/compare/v2.28.0...v2.28.1) (2026-03-12)


### Bug Fixes

* **auth:** prevent OverflowError in auto-refresh token retry ([#1397](https://github.com/supabase/supabase-py/issues/1397)) ([#1400](https://github.com/supabase/supabase-py/issues/1400)) ([08bdf38](https://github.com/supabase/supabase-py/commit/08bdf38198680ec25f85ded68dc358c75ddf6fd3))
* **postgrest:** comment out ssl error test ([#1410](https://github.com/supabase/supabase-py/issues/1410)) ([51b86be](https://github.com/supabase/supabase-py/commit/51b86becfe1a51addd59cc3f8e24e891bfd5eb4a))
* **postgrest:** remove check against message field in data payload ([#1413](https://github.com/supabase/supabase-py/issues/1413)) ([81041a4](https://github.com/supabase/supabase-py/commit/81041a4289b449e534ab46cc9cb54a08b6b7fa4f))

## [2.28.0](https://github.com/supabase/supabase-py/compare/v2.27.3...v2.28.0) (2026-02-10)


### Features

* **storage:** add list_v2 method to file_api client ([#1377](https://github.com/supabase/supabase-py/issues/1377)) ([259f4ad](https://github.com/supabase/supabase-py/commit/259f4ad42d4022eed2c44e0e9a316271cfccbde4))


### Bug Fixes

* **auth:** add missing is_sso_user, deleted_at, banned_until to User model ([#1375](https://github.com/supabase/supabase-py/issues/1375)) ([7f84a62](https://github.com/supabase/supabase-py/commit/7f84a629968b9269f233e75e28f973c1cae530d6))
* **realtime:** ensure remove_channel removes channel from channels dict ([#1373](https://github.com/supabase/supabase-py/issues/1373)) ([0923314](https://github.com/supabase/supabase-py/commit/09233140397e7921ab054dbf4d88d1899d30c244))
* **realtime:** use pop with default in _handle_message to prevent KeyError ([#1388](https://github.com/supabase/supabase-py/issues/1388)) ([baea26f](https://github.com/supabase/supabase-py/commit/baea26f7ce7f0572b4e96caaf27add29127349fe))
* **storage3:** replace print() with warnings.warn() for trailing slash notice ([#1380](https://github.com/supabase/supabase-py/issues/1380)) ([50b099f](https://github.com/supabase/supabase-py/commit/50b099fa06efa643d1d43830e4497e21972e46bc))

## [2.27.3](https://github.com/supabase/supabase-py/compare/v2.27.2...v2.27.3) (2026-02-03)


### Bug Fixes

* deprecate python 3.9 in all packages ([#1365](https://github.com/supabase/supabase-py/issues/1365)) ([cc72ed7](https://github.com/supabase/supabase-py/commit/cc72ed75d4c2d05514476d4e8f2786f5e09a174b))
* ensure storage_url has trailing slash to prevent warning ([#1367](https://github.com/supabase/supabase-py/issues/1367)) ([4267ff1](https://github.com/supabase/supabase-py/commit/4267ff134542a742c8cabb1daf01597c3198494d))

## [2.27.2](https://github.com/supabase/supabase-py/compare/v2.27.1...v2.27.2) (2026-01-14)


### Bug Fixes

* **ci:** generate new token for release-please ([#1348](https://github.com/supabase/supabase-py/issues/1348)) ([c2ad37f](https://github.com/supabase/supabase-py/commit/c2ad37f9dc2c5a73d9a1ea06f723e0810ab6aecd))
* **ci:** run CI when .github files change ([#1349](https://github.com/supabase/supabase-py/issues/1349)) ([a221aac](https://github.com/supabase/supabase-py/commit/a221aac029a36693e325125ad036c34936617247))
* **realtime:** ammend reconnect logic to not unsubscribe ([#1346](https://github.com/supabase/supabase-py/issues/1346)) ([cfbe594](https://github.com/supabase/supabase-py/commit/cfbe5943cbc45679bd85dcfd6860c98435912011))

## [2.27.1](https://github.com/supabase/supabase-py/compare/v2.27.0...v2.27.1) (2026-01-06)


### Bug Fixes

* **realtime:** use 'event' instead of 'events' in postgres_changes protocol ([#1339](https://github.com/supabase/supabase-py/issues/1339)) ([c1e7986](https://github.com/supabase/supabase-py/commit/c1e7986c5ef6406b1e966cc7aa69971876ef5934))
* **storage:** catch bad responses from server ([#1344](https://github.com/supabase/supabase-py/issues/1344)) ([ddb5054](https://github.com/supabase/supabase-py/commit/ddb50547db2742411a7ca78fef243f3c5616d57d))

## [2.27.0](https://github.com/supabase/supabase-py/compare/v2.26.0...v2.27.0) (2025-12-16)


### Features

* **auth:** add X (OAuth 2.0) provider ([#1335](https://github.com/supabase/supabase-py/issues/1335)) ([f600f96](https://github.com/supabase/supabase-py/commit/f600f96b521d306f07a21601c58c61dc7fc29c68))


### Bug Fixes

* **storage:** replace deprecated pydantic Extra with literal values ([#1334](https://github.com/supabase/supabase-py/issues/1334)) ([6df3545](https://github.com/supabase/supabase-py/commit/6df354578560fdd2a1a50380420c10b436e7bca1))

## [2.26.0](https://github.com/supabase/supabase-py/compare/v2.25.1...v2.26.0) (2025-12-15)


### Features

* **storage:** add pyiceberg wrapper ([#1326](https://github.com/supabase/supabase-py/issues/1326)) ([08e3b4c](https://github.com/supabase/supabase-py/commit/08e3b4caa47badae3df9116c277b3df326e84a53))
* **supabase:** use yarl URL builder in supabase as well ([#1331](https://github.com/supabase/supabase-py/issues/1331)) ([78ebf2c](https://github.com/supabase/supabase-py/commit/78ebf2c62107bd2cfc7e2ee4bcdd3388f091a6e3))


### Bug Fixes

* **storage:** remove v1 from path concatenation ([#1330](https://github.com/supabase/supabase-py/issues/1330)) ([e3ddf40](https://github.com/supabase/supabase-py/commit/e3ddf408293caa318f25fc2c3048373442ac6edc))

## [2.25.1](https://github.com/supabase/supabase-py/compare/v2.25.0...v2.25.1) (2025-12-09)


### Bug Fixes

* **storage:** add query parameters option to download ([#1327](https://github.com/supabase/supabase-py/issues/1327)) ([63f7226](https://github.com/supabase/supabase-py/commit/63f72260b8d68cac4185b66517f58cbb2b40365f))

## [2.25.0](https://github.com/supabase/supabase-py/compare/v2.24.0...v2.25.0) (2025-12-03)


### Features

* **storage:** add vector and analytics buckets support ([#1318](https://github.com/supabase/supabase-py/issues/1318)) ([fd0c122](https://github.com/supabase/supabase-py/commit/fd0c1220e4fbf13f0953953df0b58ddeadce0bd9))

## [2.24.0](https://github.com/supabase/supabase-py/compare/v2.23.3...v2.24.0) (2025-11-07)


### Features

* add more workspace linting rules ([#1304](https://github.com/supabase/supabase-py/issues/1304)) ([31704ac](https://github.com/supabase/supabase-py/commit/31704aceae8757c08fe314925337202337f6adb1))

### Breaking changes

* Removed `SyncClient` classes from both `supabase_auth` and `supabase_functions`, in favor of plain `httpx.Client`s instead.

## [2.23.3](https://github.com/supabase/supabase-py/compare/v2.23.2...v2.23.3) (2025-11-06)


### Bug Fixes

* mypy supabase ([#1298](https://github.com/supabase/supabase-py/issues/1298)) ([185a149](https://github.com/supabase/supabase-py/commit/185a14951048900a9d9c1b4559fb189cf03c45e6))
* **realtime:** cancel timeout task if a successful response arrives ([#1300](https://github.com/supabase/supabase-py/issues/1300)) ([7e3b81a](https://github.com/supabase/supabase-py/commit/7e3b81a5e2f49583eea405ca4c04ea0f6aa68b51))

## [2.23.2](https://github.com/supabase/supabase-py/compare/v2.23.1...v2.23.2) (2025-11-03)


### Bug Fixes

* **storage:** read _base_url instead of _client.base_url inside signed url creation ([#1295](https://github.com/supabase/supabase-py/issues/1295)) ([a81b074](https://github.com/supabase/supabase-py/commit/a81b0746fef6e06c0f405fd75c6d2a862fce1682))

## [2.23.1](https://github.com/supabase/supabase-py/compare/v2.23.0...v2.23.1) (2025-11-03)


### Bug Fixes

* **auth:** pass ConfigDict into with_config instead of kwargs ([#1292](https://github.com/supabase/supabase-py/issues/1292)) ([78b6d53](https://github.com/supabase/supabase-py/commit/78b6d533f03a1d577fdf23da14911e20c500ea4e))

## [2.23.0](https://github.com/supabase/supabase-py/compare/v2.22.4...v2.23.0) (2025-10-31)


### Features

* **auth:** add OAuth 2.1 client admin endpoints ([#1240](https://github.com/supabase/supabase-py/issues/1240)) ([9ab912b](https://github.com/supabase/supabase-py/commit/9ab912b7b3363af4576e78c76ce8c6f2721cc039))


### Bug Fixes

* **auth:** more linting rules ([#1289](https://github.com/supabase/supabase-py/issues/1289)) ([a892c43](https://github.com/supabase/supabase-py/commit/a892c43701b0809eb4e3face210cc44866a77bed))
* **auth:** return auth_response from exchange_code_for_session instead of response dict ([#1288](https://github.com/supabase/supabase-py/issues/1288)) ([7159116](https://github.com/supabase/supabase-py/commit/715911654ece1c326785e0c62fde5572ba3dcd74))
* **storage:** add upsert option for signed bucket ([#1283](https://github.com/supabase/supabase-py/issues/1283)) ([ce4381a](https://github.com/supabase/supabase-py/commit/ce4381aa5a20c7ea8f748d885a447b52223bc1c9))

## [2.22.4](https://github.com/supabase/supabase-py/compare/v2.22.3...v2.22.4) (2025-10-30)


### Bug Fixes

* **auth:** mypy auth ([#1282](https://github.com/supabase/supabase-py/issues/1282)) ([5c07a73](https://github.com/supabase/supabase-py/commit/5c07a73df1f40c30aa6ae695b57de99220d9f612))

## [2.22.3](https://github.com/supabase/supabase-py/compare/v2.22.2...v2.22.3) (2025-10-28)


### Bug Fixes

* **supabase:** pin dependencies versions ([#1273](https://github.com/supabase/supabase-py/issues/1273)) ([5f65227](https://github.com/supabase/supabase-py/commit/5f65227ddec8fee13693b108f3c7048b4e66fcdf))

## [2.22.2](https://github.com/supabase/supabase-py/compare/v2.22.1...v2.22.2) (2025-10-24)


### Bug Fixes

* **storage:** reconstruct path back instead of returning a tuple ([#1267](https://github.com/supabase/supabase-py/issues/1267)) ([557f1b2](https://github.com/supabase/supabase-py/commit/557f1b2b5e84da52815e7a4abce76034ca2facc0))

## [2.22.1](https://github.com/supabase/supabase-py/compare/v2.22.0...v2.22.1) (2025-10-21)


### Bug Fixes

* evaluate output of release-please correctly ([#1259](https://github.com/supabase/supabase-py/issues/1259)) ([c2a306e](https://github.com/supabase/supabase-py/commit/c2a306e12cb3ed268fd96e90350963e0425b2c8e))
* **postgrest:** fix execute type definition ([#1262](https://github.com/supabase/supabase-py/issues/1262)) ([bc74c0d](https://github.com/supabase/supabase-py/commit/bc74c0decabbd0e25df38bbd2ea43cafd6bd45a4))

## [2.22.0](https://github.com/supabase/supabase-py/compare/v2.21.1...v2.22.0) (2025-10-08)


### Features

* **realtime:** add support for broadcast replay configuration ([#1235](https://github.com/supabase/supabase-py/issues/1235)) ([bc2cf08](https://github.com/supabase/supabase-py/commit/bc2cf081b453af1bb322a0612673e1f91c449a44))


### Bug Fixes

* do not mutate httpx client inside storage, postgrest and functions ([#1249](https://github.com/supabase/supabase-py/issues/1249)) ([0543b91](https://github.com/supabase/supabase-py/commit/0543b912b19e37cec26b54fc4fd938a27272d211))

## [2.21.1](https://github.com/supabase/supabase-py/compare/v2.21.0...v2.21.1) (2025-10-03)


### Bug Fixes

* **ci:** fix ci action to reference output of release-please job ([#1242](https://github.com/supabase/supabase-py/issues/1242)) ([db0e152](https://github.com/supabase/supabase-py/commit/db0e1524c4c904a224dff744192e83010e42f8c5))

## [2.21.0](https://github.com/supabase/supabase-py/compare/v2.20.0...v2.21.0) (2025-10-03)


### Features

* **functions:** add region as forceFunctionRegion query parameter ([#1236](https://github.com/supabase/supabase-py/issues/1236)) ([8b4b56c](https://github.com/supabase/supabase-py/commit/8b4b56c1ac1c313d717551304e3684261d00d717))
* **postgrest:** fix postgrest typing ([#1231](https://github.com/supabase/supabase-py/issues/1231)) ([82f60b9](https://github.com/supabase/supabase-py/commit/82f60b9d77a759622e50854ff63aee0f59b95515))
* **realtime:** add presence enabled flag on join payload ([#1229](https://github.com/supabase/supabase-py/issues/1229)) ([6be6c0c](https://github.com/supabase/supabase-py/commit/6be6c0cdbbbd70259c4919f3b3b442358c0778f9))


### Bug Fixes

* unify changelogs ([#1241](https://github.com/supabase/supabase-py/issues/1241)) ([33038ba](https://github.com/supabase/supabase-py/commit/33038ba0e075a62ce4eaf0cfd240d93a10322ad3))

## CHANGELOG

## v.2.20.0 (and lower)

For version 2.20.0 or lower, please consult `src/{package}/CHANGELOG.md` for individual packages changes. Since version 2.21.0, the changelogs for all subpackages have been unified into this single file, for their versions are unified into a single one.
