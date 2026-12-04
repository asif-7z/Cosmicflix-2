

# def palindrome(string):
#     lower_string = string.lower()
#     return lower_string == lower_string[::-1]

# string = "ABA"
# print(palindrome(string))



# count the nuber and alphbets seprately
# def capital(string):
#     num = []
#     alpha = []
#     for i in string:
#         if i.isalpha():
#             print(i)
#             alpha.append(i)
#         elif i.isdigit():
#             num.append(i)
#         else:
#             pass
        
#     count_alpha = len(alpha)
#     count_num = len(num)

#     print(count_alpha)
#     print(count_num)



# string = "hello world 123"
# capital(string)

def capital(string):
    words = string.split()
    sent = []
    for i in words:
        cap = i.capitalize()
        sent.append(cap)
    result = " ".join(sent)
    print(result)
        
        

string = "hello asif"
capital(string)