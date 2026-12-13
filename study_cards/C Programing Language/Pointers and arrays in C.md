## Pointers and arrays in the C language

A pointer is a variable that stores the memory address of another variable.

- A pointer is declared using its data type followed by an asterisk ```*``` and the pointer name, indicating the type of data it can store the address of.
- The ```*``` symbol has two purposes in C: it is used to declare a pointer and to dereference a pointer to access the value it points to.
- C has a built-in operator to obtain the address for any variable. The ```&``` operator, called the reference-of operator, takes a variable and gives you a pointer to the variable. 

#### Example:
```c
#include <stdio.h>

int main()
{

    // Normal Variable
    int var = 10;

    // Pointer Variable ptr that stores address of var
    int *ptr = &var;

    // writes the value 5 to the memory location ptr 
    *ptr = 5;

    // Directly accessing ptr will give us an address
    printf("the address of var is: %p", ptr);

    // Dereferencing ptr to access the value
    printf("the value of var is: %d", *ptr);

    return 0;
}
```

## Size of Pointers
The size of a pointer in C depends on the architecture (bit system) of the machine, not the data type it points to.

On a 32-bit system, all pointers typically occupy 4 bytes.
On a 64-bit system, all pointers typically occupy 8 bytes.

## Types of Pointers

- A **NULL Pointer** is a pointer that does not point to any valid memory location. It is created by assigning the value NULL.

- A **Void pointers** is a pointer of type Void that does not have an associated data type. It is also known as a generic pointer because it can store the address of any data type.

- A **Wild pointer** is a pointer that has been declared but not initialized with a valid memory address. Using a wild pointer results in undefined behavior.

- A **Wild pointer** is a pointer that has been declared but not initialized with a valid memory address. Using a wild pointer results in undefined behavior.

- A **Dangling pointer** is a pointer that refers to a memory location that has already been deallocated or freed. Accessing such a pointer leads to undefined behavior.

Always initialize pointers with a valid address or NULL before using them to avoid errors. And whenever freeing memory also remember to set any pointers to that variable to NULL.

## Arrays
An array in C is a data structure that enables users to store a fixed-size sequence of elements of the same data type. Elements are accessed using zero-based indexing (the first element is at index 0).

Here is the syntax for declaring an array in C:
```c
// declare a ampty array of size length.
type name[length];

// declare a array using values.
type name[length] = {value_0,value_1,value_2};
```

#### Example:
```c
#include <stdio.h>

int main() {
  int numbers[] = {5, 10, 15, 20, 25};

  for (int i = 0; i < 5; i++) {
    printf("%d\n", numbers[i]);
  }

  return 0;
}

```
Note that under the hood ```numbers``` is actually a pointer to the memory location of ```numbers[0]```, You can think of the array having a base address b and the address of an element at index i has this address:

```b+s×i```

where ```s``` is the size of the elements, in bytes.

## Arrays of arrays
its also possible to have array of arrays, or a array of pointers. That can have as many dimensions as needed.

```
#include <stdio.h>

int main() {
  
    // Create and initialize an array with 3 rows
  	// and 2 columns
    int arr[3][2] = { { 0, 1 }, { 2, 3 }, { 4, 5 } };

    // Print each array element's value
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 2; j++) {
            printf("arr[%d][%d]: %d    ", i, j, arr[i][j]);
        }
      	printf("\n");
    }
    return 0;
}
```

sources:
https://www.geeksforgeeks.org/c/c-pointers/
https://www.codecademy.com/resources/docs/c/arrays
https://www.geeksforgeeks.org/c/multidimensional-arrays-in-c/
