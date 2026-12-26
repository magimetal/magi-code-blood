# magi-tokenizer 0.1.1 (Apache-2.0)

Source: [blood-v0.1.1](https://github.com/magimetal/magi-tokenizer/tree/a833f25da8436ec0293268bd56c7686742742847/blood), commit a833f25da8436ec0293268bd56c7686742742847. See LICENSE and NOTICE.

Upstream compiles on Blood 0.0.22. Its package name magi reserves all magi.* namespaces, conflicting with this application's packages. The compiler rejects package aliases. This workspace member relocates the package and namespace to tokenizer. No additional caps, external rank files, or FFI. Local members do not change package.lock.

To reproduce, take blood/*.blood and blood/generated/*.blood plus LICENSE and NOTICE at that commit. Rename the package and namespace only. Split the generated packed_o200k_base append statements into sequential helpers in groups of 24 for source tooling. The original initializer blob is 8e6cd21a891275c9dd2859b8442f65241addc06d. No rank or algorithm changes. Run blood test tokenizer and blood test packages.
